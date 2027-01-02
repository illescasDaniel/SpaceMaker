// QR codes (ISO/IEC 18004, model 2) in byte mode: Encode makes the modules of a code, ToSvg a picture of it.
// The code has nothing of SpaceMaker in it, so that it can move to dafny-plus.
//
// Proved: no index out of range, the sizes, which inputs are too long, and that the error correction codewords are the
// remainder of the division that Reed-Solomon defines. That a scanner reads the result is checked by tests that decode.
module Domain.Qr {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import opened Plus.Buffers
	import Plus.Format

	// How much of the code can be lost: about 7, 15, 25 and 30 percent.
	datatype Level = Low | Medium | Quartile | High

	// size * size modules, row by row.
	datatype Code = Code(size: nat, dark: seq<bool>) {
		predicate Valid() {
			21 <= size <= 177 && |dark| == size * size
		}
	}

	// ---- versions: how large a code is and what fits into it ----

	function SizeOf(version: nat): nat {
		17 + 4 * version
	}

	// Error correction codewords in each block, for versions 1 to 40 (table 9 of the standard).
	function EccPerBlock(version: nat, level: Level): (ecc: nat)
		requires 1 <= version <= 40
		ensures 7 <= ecc <= 30
	{
		var row: seq<nat> := match level
			case Low => [7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22, 24, 28, 30, 28, 28,
				28, 28, 30, 30, 26, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30]
			case Medium => [10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26,
				26, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28]
			case Quartile => [13, 22, 18, 26, 18, 24, 18, 22, 20, 24, 28, 26, 24, 20, 30, 24, 28, 28, 26, 30,
				28, 30, 30, 30, 30, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30]
			case High => [17, 28, 22, 16, 22, 28, 26, 26, 24, 28, 24, 28, 22, 24, 24, 30, 28, 28, 26, 28,
				30, 24, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30];
		row[version - 1]
	}

	// Blocks into which the codewords are split, for versions 1 to 40 (table 9 of the standard).
	function Blocks(version: nat, level: Level): (blocks: nat)
		requires 1 <= version <= 40
		ensures 1 <= blocks <= 81
	{
		var row: seq<nat> := match level
			case Low => [1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7, 8,
				8, 9, 9, 10, 12, 12, 12, 13, 14, 15, 16, 17, 18, 19, 19, 20, 21, 22, 24, 25]
			case Medium => [1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16,
				17, 17, 18, 20, 21, 23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49]
			case Quartile => [1, 1, 2, 2, 4, 4, 6, 6, 8, 8, 8, 10, 12, 16, 12, 17, 16, 18, 21, 20,
				23, 23, 25, 27, 29, 34, 34, 35, 38, 40, 43, 45, 48, 51, 53, 56, 59, 62, 65, 68]
			case High => [1, 1, 2, 4, 4, 4, 5, 6, 8, 8, 11, 11, 16, 16, 18, 16, 19, 21, 25, 25,
				25, 34, 30, 32, 35, 37, 40, 42, 45, 48, 51, 54, 57, 60, 63, 66, 70, 74, 77, 81];
		assert forall i | 0 <= i < |row| :: 1 <= row[i] <= 81;
		row[version - 1]
	}

	// Modules that are left for codewords, beside the patterns that every code of the version has.
	function RawModules(version: nat): int {
		var all := (16 * version + 128) * version + 64;
		var aligned := version / 7 + 2;
		var lessAlignment := if version < 2 then 0 else (25 * aligned - 10) * aligned - 55;
		all - lessAlignment - (if version < 7 then 0 else 36)
	}

	lemma RawModulesBound(version: nat)
		requires 1 <= version <= 40
		ensures RawModules(version) <= 31329
	{
		Grows(16 * version + 128, 768, version);
		var aligned := version / 7 + 2;
		if 2 <= version {
			Grows(1, 25 * aligned - 10, aligned);
			Grows(40, 25 * aligned - 10, aligned);
		}
	}

	// Codewords that carry data, the header included.
	function DataCodewords(version: nat, level: Level): int
		requires 1 <= version <= 40
	{
		RawModules(version) / 8 - EccPerBlock(version, level) * Blocks(version, level)
	}

	// Bytes that fit: the header takes 12 bits up to version 9 and 20 bits from version 10, where the length has 16.
	function Capacity(version: nat, level: Level): int
		requires 1 <= version <= 40
	{
		DataCodewords(version, level) - (if version <= 9 then 2 else 3)
	}

	// The smallest version from `from` on in which `length` bytes fit.
	function VersionFor(length: nat, level: Level, from: nat := 1): (r: Option<nat>)
		requires 1 <= from <= 41
		ensures r.Some? ==> from <= r.value <= 40 && length <= Capacity(r.value, level)
		ensures r.None? ==> forall v | from <= v <= 40 :: Capacity(v, level) < length
		decreases 41 - from
	{
		if from == 41 then None
		else if length <= Capacity(from, level) then Some(from)
		else VersionFor(length, level, from + 1)
	}

	// ---- GF(256) and Reed-Solomon ----

	// x times the polynomial a, modulo x^8 + x^4 + x^3 + x^2 + 1.
	function Double(a: bv8): bv8 {
		if a & 0x80 == 0 then a << 1 else (a << 1) ^ 0x1D
	}

	// The product in GF(256): a times each power of x that b has.
	function Times(a: bv8, b: bv8, bits: nat := 8): bv8
		decreases bits
	{
		if bits == 0 then 0
		else (if b & 1 == 0 then 0 else a) ^ Times(Double(a), b >> 1, bits - 1)
	}

	// Codeword i of the remainder after one more codeword of the dividend.
	function Stepped(remainder: seq<bv8>, next: bv8, divisor: seq<bv8>, i: nat): bv8
		requires i < |divisor| == |remainder|
	{
		(if i + 1 < |divisor| then remainder[i + 1] else 0) ^ Times(divisor[i], next ^ remainder[0])
	}

	// The remainder after one more codeword of the dividend.
	function DivisionStep(remainder: seq<bv8>, next: bv8, divisor: seq<bv8>): (r: seq<bv8>)
		requires 0 < |divisor| == |remainder|
		ensures |r| == |divisor|
	{
		seq(|divisor|, i requires 0 <= i < |divisor| => Stepped(remainder, next, divisor, i))
	}

	// The remainder of data(x) * x^n divided by x^n + divisor(x), highest power first: the error correction codewords.
	ghost function Remainder(data: seq<bv8>, divisor: seq<bv8>): (r: seq<bv8>)
		requires 0 < |divisor|
		ensures |r| == |divisor|
	{
		if |data| == 0 then seq(|divisor|, _ => 0)
		else DivisionStep(Remainder(data[..|data| - 1], divisor), data[|data| - 1], divisor)
	}

	// The generator polynomial (x - 1)(x - 2)(x - 4)..., without its leading 1.
	method Generator(degree: nat) returns (g: array<bv8>)
		requires 0 < degree
		ensures fresh(g) && g.Length == degree
	{
		g := new bv8[degree](_ => 0);
		g[degree - 1] := 1;
		var root: bv8 := 1;
		for n := 0 to degree {
			for i := 0 to degree {
				g[i] := Times(g[i], root) ^ (if i + 1 < degree then g[i + 1] else 0);
			}
			root := Double(root);
		}
	}

	// All multiples of the divisor, so that a step of the division is one look-up for each codeword: the divisor times f
	// begins at f * |divisor|.
	method Multiples(divisor: seq<bv8>) returns (multiples: seq<bv8>)
		requires 0 < |divisor| <= 30
		ensures IsMultiples(multiples, divisor)
	{
		var n := |divisor|;
		var table := new bv8[256 * n];
		for k := 0 to 256 * n
			invariant forall j | 0 <= j < k :: table[j] == Multiple(divisor, j)
		{
			table[k] := Multiple(divisor, k);
		}
		multiples := table[..];
	}

	function Multiple(divisor: seq<bv8>, place: nat): bv8
		requires 0 < |divisor| && place < 256 * |divisor|
	{
		var factor := place / |divisor|;
		assert factor < 256;
		Times(divisor[place % |divisor|], factor as bv8)
	}

	ghost predicate IsMultiples(table: seq<bv8>, divisor: seq<bv8>) {
		0 < |divisor| && |table| == 256 * |divisor| &&
		forall j | 0 <= j < |table| :: table[j] == Multiple(divisor, j)
	}

	lemma LookUp(table: seq<bv8>, divisor: seq<bv8>, factor: bv8, i: nat)
		requires IsMultiples(table, divisor) && i < |divisor|
		ensures factor as int * |divisor| + i < |table|
		ensures table[factor as int * |divisor| + i] == Times(divisor[i], factor)
	{
		var n := |divisor|;
		var f := factor as int;
		InTable(f, i, n, 256);
		var place := f * n + i;
		Quotient(f, i, n);
		assert Multiple(divisor, place) == Times(divisor[i], factor);
	}

	lemma Quotient(q: nat, r: nat, d: nat)
		requires r < d
		ensures (q * d + r) / d == q && (q * d + r) % d == r
	{
		var x := q * d + r;
		var q', r' := x / d, x % d;
		assert (q - q') * d == r' - r;
		if q > q' {
			Grows(1, q - q', d);
		} else if q < q' {
			Grows(1, q' - q, d);
			assert (q' - q) * d == r - r';
		}
	}

	lemma Grows(a: nat, b: nat, d: nat)
		requires a <= b
		ensures a * d <= b * d
	{
	}

	// r := DivisionStep(r, next, divisor), in place.
	method {:isolate_assertions} Divide(r: array<bv8>, next: bv8, divisor: seq<bv8>, table: seq<bv8>)
		requires 0 < |divisor| <= 30 && r.Length == |divisor| && IsMultiples(table, divisor)
		modifies r
		ensures r[..] == DivisionStep(old(r[..]), next, divisor)
	{
		hide Times, Multiple, IsMultiples, Stepped;
		var n := |divisor| as uint32;
		ghost var before := r[..];
		var factor := next ^ r[0];
		var row := Row(factor, n);
		for i: uint32 := 0 to n
			invariant forall j | 0 <= j < i as int :: r[j] == Stepped(before, next, divisor, j)
			invariant forall j | i as int <= j < n as int :: r[j] == before[j]
		{
			LookUp(table, divisor, factor, i as int);
			var above := if i + 1 < n then r[i + 1] else 0;
			r[i] := above ^ table[row + i];
			assert r[i as int] == Stepped(before, next, divisor, i as int) by {
				reveal Stepped;
			}
		}
	}

	// Where the multiples for a factor begin.
	method Row(factor: bv8, n: uint32) returns (row: uint32)
		requires n <= 30
		ensures row as int == factor as int * n as int <= 255 * 30
	{
		var f := factor as uint32;
		assert f as int == factor as int <= 255;
		Grows(f as int, 255, n as int);
		row := f * n;
	}

	// Remainder(data[from..to], divisor).
	method ErrorCorrection(data: array<bv8>, from: nat, to: nat, divisor: seq<bv8>, table: seq<bv8>) returns (r: array<bv8>)
		requires from <= to <= data.Length
		requires 0 < |divisor| <= 30 && IsMultiples(table, divisor)
		ensures fresh(r) && r.Length == |divisor| && r[..] == Remainder(data[from..to], divisor)
	{
		hide Times, IsMultiples, DivisionStep;
		r := new bv8[|divisor|](_ => 0);
		assert data[from..from] == [];
		assert r[..] == Remainder(data[from..from], divisor);
		for k := from to to
			invariant r[..] == Remainder(data[from..k], divisor)
		{
			Divide(r, data[k], divisor, table);
			assert data[from..k + 1][..k - from] == data[from..k];
		}
	}

	// ---- codewords ----

	// The header of byte mode, the bytes, and padding: 4 bits of mode, the length, the data, 4 zero bits, then 236 and 17.
	method DataWords(bytes: seq<uint8>, version: nat, level: Level) returns (words: array<bv8>)
		requires 1 <= version <= 40 && |bytes| <= Capacity(version, level)
		ensures fresh(words) && words.Length == DataCodewords(version, level)
	{
		RawModulesBound(version);
		words := new bv8[DataCodewords(version, level)](_ => 0);
		var length := |bytes| as uint32;
		var header: uint32;
		if version <= 9 {
			words[0] := (0x40 + length / 16) as bv8;
			header := 1;
		} else {
			words[0] := (0x40 + length / 4096) as bv8;
			words[1] := (length / 16 % 256) as bv8;
			header := 2;
		}
		// Each byte is split over two codewords, as the header ends in the middle of one.
		var carry := (length % 16) as bv8 << 4;
		for i: uint32 := 0 to length {
			var byte := bytes[i] as bv8;
			words[header + i] := carry | (byte >> 4);
			carry := byte << 4;
		}
		words[header + length] := carry;
		var pad: bv8 := 236;
		for i := (header + length) as nat + 1 to words.Length {
			words[i] := pad;
			pad := if pad == 236 then 17 else 236;
		}
	}

	// A place in a table of `height` rows is inside it.
	lemma InTable(row: nat, column: nat, width: nat, height: nat)
		requires row < height && column < width
		ensures row * width + column < width * height
	{
		Grows(row + 1, height, width);
	}

	// target[first], target[first + stride], ... := source[from..from + count].
	method Spread(source: array<bv8>, from: nat, count: nat, target: array<bv8>, first: nat, stride: nat)
		requires source != target && from + count <= source.Length
		requires count == 0 || first + (count - 1) * stride < target.Length
		modifies target
	{
		var place := first;
		for k := 0 to count
			invariant place == first + k * stride
		{
			Grows(k, count - 1, stride);
			target[place] := source[from + k];
			place := place + stride;
		}
	}

	// Splits the data into blocks, adds the error correction of each, and interleaves: first the first codeword of every
	// block, then the second, and so on. The last blocks are one codeword longer.
	method Codewords(data: array<bv8>, version: nat, level: Level) returns (all: array<bv8>)
		requires 1 <= version <= 40 && data.Length == DataCodewords(version, level)
		ensures fresh(all) && all.Length == RawModules(version) / 8
	{
		hide Times, IsMultiples, Remainder, BlockStart, EccPerBlock, Blocks, RawModules;
		var blocks, ecc := Blocks(version, level), EccPerBlock(version, level);
		var short, long := data.Length / blocks, data.Length % blocks;
		var firstLong := blocks - long;
		var generator := Generator(ecc);
		var divisor := generator[..];
		var table := Multiples(divisor);
		all := new bv8[data.Length + ecc * blocks](_ => 0);
		assert data.Length == blocks * short + long;
		var start: nat := 0;
		assert BlockStart(0, short, firstLong) == 0 by {
			reveal BlockStart;
		}
		for b := 0 to blocks
			invariant start == BlockStart(b, short, firstLong)
		{
			var length := short + (if b < firstLong then 0 else 1);
			BlockFits(b, blocks, short, long, ecc);
			Spread(data, start, short, all, b, blocks);
			if b >= firstLong {
				all[short * blocks + (b - firstLong)] := data[start + short];
			}
			var correction := ErrorCorrection(data, start, start + length, divisor, table);
			Spread(correction, 0, ecc, all, data.Length + b, blocks);
			start := start + length;
		}
	}

	// Where block b begins in the data: the blocks from firstLong on have one codeword more.
	ghost function BlockStart(b: nat, short: nat, firstLong: int): int {
		b * short + (if b < firstLong then 0 else b - firstLong)
	}

	// Block b is followed by the next one and ends inside the data, and its codewords have places after interleaving.
	lemma BlockFits(b: nat, blocks: nat, short: nat, long: nat, ecc: nat)
		requires b < blocks && long < blocks && 0 < ecc
		ensures BlockStart(b + 1, short, blocks - long) ==
			BlockStart(b, short, blocks - long) + short + (if b < blocks - long then 0 else 1)
		ensures BlockStart(b + 1, short, blocks - long) <= blocks * short + long
		ensures short == 0 || b + (short - 1) * blocks < blocks * short
		ensures b + (ecc - 1) * blocks < ecc * blocks
	{
		Grows(b + 1, blocks, short);
		assert (b + 1) * short == b * short + short;
	}

	// ---- the modules ----

	// `dark` is what is seen; `fixed` marks the modules of patterns, which carry no data and are not masked.
	datatype Grid = Grid(size: uint32, dark: array<bool>, fixed: array<bool>) {
		predicate Valid() {
			21 <= size <= 177 && dark != fixed && dark.Length == size as int * size as int == fixed.Length
		}
	}

	function At(x: uint32, y: uint32, size: uint32): (i: uint32)
		requires x < size && y < size && size <= 177
		ensures i as int == y as int * size as int + x as int < size as int * size as int
	{
		InTable(y as int, x as int, size as int, size as int);
		assert size as int * size as int <= 177 * 177;
		y * size + x
	}

	// Sets a module of a pattern. What is outside the code is left out: patterns are drawn with their margin.
	method Mark(g: Grid, x: int, y: int, dark: bool)
		requires g.Valid()
		modifies g.dark, g.fixed
	{
		if 0 <= x < g.size as int && 0 <= y < g.size as int {
			var i := At(x as uint32, y as uint32, g.size);
			g.dark[i] := dark;
			g.fixed[i] := true;
		}
	}

	// A square of rings around (cx, cy); the rings at the distances in `light` are light.
	method Rings(g: Grid, cx: int, cy: int, radius: nat, light: set<int>)
		requires g.Valid()
		modifies g.dark, g.fixed
	{
		for dy := -(radius as int) to radius + 1 {
			for dx := -(radius as int) to radius + 1 {
				var across := if dx < 0 then -dx else dx;
				var down := if dy < 0 then -dy else dy;
				Mark(g, cx + dx, cy + dy, (if across < down then down else across) !in light);
			}
		}
	}

	// Centres of the alignment patterns along one side: 6, and then evenly spaced up to 7 before the far edge.
	method AlignmentPositions(version: nat) returns (positions: seq<int>)
		requires 1 <= version <= 40
	{
		if version == 1 {
			return [];
		}
		var count := version / 7 + 2;
		var step := (version * 8 + count * 3 + 5) / (count * 4 - 4) * 2;
		positions := [];
		var place := SizeOf(version) - 7;
		for i := 1 to count {
			positions := [place] + positions;
			place := place - step;
		}
		positions := [6] + positions;
	}

	// The patterns that depend on the version only. The places of the format bits are marked here and written later.
	method DrawPatterns(g: Grid, version: nat)
		requires g.Valid() && 1 <= version <= 40
		modifies g.dark, g.fixed
	{
		var size := g.size as int;
		for i := 0 to size {
			Mark(g, 6, i, i % 2 == 0);
			Mark(g, i, 6, i % 2 == 0);
		}
		// The three finder patterns, each with its light margin.
		Rings(g, 3, 3, 4, {2, 4});
		Rings(g, size - 4, 3, 4, {2, 4});
		Rings(g, 3, size - 4, 4, {2, 4});
		var positions := AlignmentPositions(version);
		var last := |positions| - 1;
		for i := 0 to |positions| {
			for j := 0 to |positions| {
				// Three corners belong to the finder patterns.
				if !((i == 0 && j == 0) || (i == 0 && j == last) || (i == last && j == 0)) {
					Rings(g, positions[i], positions[j], 2, {1});
				}
			}
		}
		DrawFormat(g, Medium, 0);
		if version >= 7 {
			DrawVersion(g, version);
		}
	}

	// `data` followed by `bits` check bits of a BCH code with the given generator polynomial.
	function Bch(data: bv32, bits: nat, generator: bv32): bv32
		requires 0 < bits <= 12
	{
		(data << bits) | CheckBits(data, bits, generator, bits)
	}

	function CheckBits(rest: bv32, bits: nat, generator: bv32, left: nat): bv32
		requires 0 < bits <= 12
		decreases left
	{
		if left == 0 then rest
		else CheckBits((rest << 1) ^ (if (rest >> (bits - 1)) & 1 == 0 then 0 else generator), bits, generator, left - 1)
	}

	function Bit(word: bv32, i: int): bool
		requires 0 <= i < 32
	{
		(word >> i) & 1 == 1
	}

	// The level and the mask, twice (7.9 of the standard).
	method DrawFormat(g: Grid, level: Level, mask: nat)
		requires g.Valid() && mask < 8
		modifies g.dark, g.fixed
	{
		var levelBits: bv32 := match level case Low => 1 case Medium => 0 case Quartile => 3 case High => 2;
		var word := Bch((levelBits << 3) | mask as bv32, 10, 0x537) ^ 0x5412;
		var size := g.size as int;
		for i := 0 to 15 {
			var bit := Bit(word, i);
			// Around the top left finder, stepping over the timing patterns.
			if i < 8 {
				Mark(g, 8, if i < 6 then i else i + 1, bit);
			} else {
				Mark(g, if i == 8 then 7 else 14 - i, 8, bit);
			}
			// Half beside the top right finder, half beside the bottom left one.
			if i < 8 {
				Mark(g, size - 1 - i, 8, bit);
			} else {
				Mark(g, 8, size - 15 + i, bit);
			}
		}
		Mark(g, 8, size - 8, true);
	}

	// The version, twice, from version 7 on (7.10 of the standard).
	method DrawVersion(g: Grid, version: nat)
		requires g.Valid() && 7 <= version <= 40
		modifies g.dark, g.fixed
	{
		var word := Bch(version as bv32, 12, 0x1F25);
		var size := g.size as int;
		for i := 0 to 18 {
			var across, down := size - 11 + i % 3, i / 3;
			Mark(g, across, down, Bit(word, i));
			Mark(g, down, across, Bit(word, i));
		}
	}

	// Writes the bits into the free modules: two columns at a time from the right, up and down in turn.
	// Modules that are left over stay light.
	method Place(g: Grid, words: array<bv8>)
		requires g.Valid() && words.Length <= 4000
		modifies g.dark
	{
		var size := g.size;
		var count := words.Length as uint32 * 8;
		var next: uint32 := 0;
		var right: uint32 := size - 1;
		var upward := true;
		while right >= 1
			invariant right < size && next <= count
			decreases right
		{
			// The column of the vertical timing pattern is skipped.
			if right == 6 {
				right := 5;
			}
			for row: uint32 := 0 to size
				invariant next <= count
			{
				var y := if upward then size - 1 - row else row;
				for side: uint32 := 0 to 2
					invariant next <= count
				{
					if side <= right {
						var i := At(right - side, y, size);
						if !g.fixed[i] && next < count {
							g.dark[i] := (words[next / 8] >> (7 - next % 8)) & 1 == 1;
							next := next + 1;
						}
					}
				}
			}
			if right < 2 {
				break;
			}
			right := right - 2;
			upward := !upward;
		}
	}

	// Whether the mask turns the module at (x, y) (table 10 of the standard).
	predicate Turns(mask: nat, x: uint32, y: uint32)
		requires x <= 177 && y <= 177
	{
		assert x as int * y as int <= 177 * 177;
		var product := x * y;
		match mask
		case 0 => (x + y) % 2 == 0
		case 1 => y % 2 == 0
		case 2 => x % 3 == 0
		case 3 => (x + y) % 3 == 0
		case 4 => (x / 3 + y / 2) % 2 == 0
		case 5 => product % 2 + product % 3 == 0
		case 6 => (product % 2 + product % 3) % 2 == 0
		case _ => ((x + y) % 2 + product % 3) % 2 == 0
	}

	// Applies the mask to the data; a second time takes it back.
	method Mask(g: Grid, mask: nat)
		requires g.Valid()
		modifies g.dark
	{
		var size := g.size;
		assert size as int * size as int <= 177 * 177;
		var count := size * size;
		for i: uint32 := 0 to count {
			if !g.fixed[i] {
				var x, y := i % size, i / size;
				assert y <= 177 by {
					if y > 177 {
						InTable(177, 0, size as int, y as int);
					}
				}
				if Turns(mask, x, y) {
					g.dark[i] := !g.dark[i];
				}
			}
		}
	}

	// ---- the penalty, by which the mask is chosen (7.8.3 of the standard) ----

	// A row, or a column: runs of 5 or more of one colour, and what looks like a finder pattern.
	method LinePenalty(g: Grid, line: uint32, column: bool) returns (score: nat)
		requires g.Valid() && line < g.size
	{
		score := 0;
		var run: uint32 := 0;
		var colour := false;
		// The last 11 modules as bits; outside the code all is light.
		var window: uint32 := 0;
		for k: uint32 := 0 to g.size + 4
			invariant run <= k && window < 0x800
		{
			var dark := false;
			if k < g.size {
				dark := g.dark[if column then At(line, k, g.size) else At(k, line, g.size)];
				if k > 0 && dark == colour {
					run := run + 1;
				} else {
					run := 1;
					colour := dark;
				}
				if run == 5 {
					score := score + 3;
				} else if run > 5 {
					score := score + 1;
				}
			}
			window := (window * 2 + (if dark then 1 else 0)) % 0x800;
			// 1011101 with 4 light modules after it, or before it.
			if window == 0x5D0 || window == 0x05D {
				score := score + 40;
			}
		}
	}

	// Blocks of 2 by 2 in one colour.
	method BlockPenalty(g: Grid) returns (score: nat)
		requires g.Valid()
	{
		var size := g.size;
		var count: uint32 := 0;
		for y: uint32 := 0 to size - 1
			invariant count as int <= y as int * 177
		{
			for x: uint32 := 0 to size - 1
				invariant count as int <= y as int * 177 + x as int
			{
				var colour := g.dark[At(x, y, size)];
				if g.dark[At(x + 1, y, size)] == colour && g.dark[At(x, y + 1, size)] == colour &&
					g.dark[At(x + 1, y + 1, size)] == colour
				{
					count := count + 1;
				}
			}
		}
		score := 3 * count as nat;
	}

	// 10 for every 5 percent by which the share of dark modules is away from half.
	method BalancePenalty(g: Grid) returns (score: nat)
		requires g.Valid()
	{
		var total := g.dark.Length;
		var count: uint32 := 0;
		assert total <= 177 * 177;
		for i: uint32 := 0 to total as uint32
			invariant count <= i
		{
			if g.dark[i] {
				count := count + 1;
			}
		}
		var away := count as int * 20 - total * 10;
		var distance := if away < 0 then -away else away;
		var steps := (distance + total - 1) / total - 1;
		score := if steps < 0 then 0 else 10 * steps;
	}

	method Penalty(g: Grid) returns (score: nat)
		requires g.Valid()
	{
		var blocks := BlockPenalty(g);
		var balance := BalancePenalty(g);
		score := blocks + balance;
		for line: uint32 := 0 to g.size {
			var row := LinePenalty(g, line, false);
			var column := LinePenalty(g, line, true);
			score := score + row + column;
		}
	}

	method BestMask(g: Grid, level: Level) returns (best: nat)
		requires g.Valid()
		modifies g.dark, g.fixed
		ensures best < 8
	{
		best := 0;
		var least := 0;
		for mask := 0 to 8
			invariant best < 8
		{
			Mask(g, mask);
			DrawFormat(g, level, mask);
			var score := Penalty(g);
			Mask(g, mask);
			if mask == 0 || score < least {
				best, least := mask, score;
			}
		}
	}

	// ---- encoding ----

	// The code of the given version with the given mask, or with the mask that makes it easiest to read.
	method EncodeAs(bytes: seq<uint8>, level: Level, version: nat, forced: Option<nat> := None) returns (code: Code)
		requires 1 <= version <= 40 && |bytes| <= Capacity(version, level)
		requires forced.Some? ==> forced.value < 8
		ensures code.Valid() && code.size == SizeOf(version)
	{
		RawModulesBound(version);
		var data := DataWords(bytes, version, level);
		var words := Codewords(data, version, level);
		var size := SizeOf(version) as uint32;
		var count := size as int * size as int;
		var dark := new bool[count](_ => false);
		var fixed := new bool[count](_ => false);
		var g := Grid(size, dark, fixed);
		DrawPatterns(g, version);
		Place(g, words);
		var mask: nat;
		if forced.Some? {
			mask := forced.value;
		} else {
			mask := BestMask(g, level);
		}
		Mask(g, mask);
		DrawFormat(g, level, mask);
		code := Code(size as nat, dark[..]);
	}

	// The smallest code for the bytes, or None when they do not fit into any.
	method Encode(bytes: seq<uint8>, level: Level := Medium) returns (r: Option<Code>)
		ensures r.None? <==> VersionFor(|bytes|, level).None?
		ensures r.Some? ==> r.value.Valid() && r.value.size == SizeOf(VersionFor(|bytes|, level).value)
	{
		var version := VersionFor(|bytes|, level);
		if version.None? {
			return None;
		}
		var code := EncodeAs(bytes, level, version.value);
		return Some(code);
	}

	// ---- SVG ----

	// Dark modules from i to the end of its row, without a gap.
	function RunLength(code: Code, i: nat): nat
		requires 0 < code.size
		decreases |code.dark| - i
	{
		if i < |code.dark| && code.dark[i] then
			1 + (if (i + 1) % code.size == 0 then 0 else RunLength(code, i + 1))
		else 0
	}

	// The outline of the run that begins at module i, if one does.
	function RunPath(code: Code, quiet: nat, i: nat): string
		requires 0 < code.size && i < |code.dark|
	{
		if !code.dark[i] || (i % code.size != 0 && code.dark[i - 1]) then ""
		else
			var length := Format.Nat(RunLength(code, i));
			"M" + Format.Nat(i % code.size + quiet) + " " + Format.Nat(i / code.size + quiet) +
			"h" + length + "v1h-" + length + "z"
	}

	// The outlines of the runs that begin before module n.
	function PathOf(code: Code, quiet: nat, n: nat): string
		requires 0 < code.size && n <= |code.dark|
	{
		if n == 0 then "" else PathOf(code, quiet, n - 1) + RunPath(code, quiet, n - 1)
	}

	function Path(code: Code, quiet: nat): string
		requires code.Valid()
	{
		PathOf(code, quiet, |code.dark|)
	} by method {
		var out := new Buffer<char>();
		for i := 0 to |code.dark|
			invariant out.Valid() && fresh(out.Own())
			invariant out.all == PathOf(code, quiet, i)
		{
			if code.dark[i] {
				out.PutAll(RunPath(code, quiet, i));
			}
		}
		var path := out.Contents();
		return path;
	}

	// A black code on white with a quiet zone of `quiet` modules around it, `scale` pixels to a module.
	function ToSvg(code: Code, quiet: nat := 4, scale: nat := 8): string
		requires code.Valid()
	{
		var units := Format.Nat(code.size + 2 * quiet);
		var pixels := Format.Nat((code.size + 2 * quiet) * scale);
		"<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"" + pixels + "\" height=\"" + pixels +
		"\" viewBox=\"0 0 " + units + " " + units + "\" shape-rendering=\"crispEdges\">" +
		"<rect width=\"" + units + "\" height=\"" + units + "\" fill=\"#fff\"/>" +
		"<path fill=\"#000\" d=\"" + Path(code, quiet) + "\"/></svg>"
	}
}
