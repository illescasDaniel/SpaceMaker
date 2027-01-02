// QR codes. The golden codes are equal to those of segno for the same version, level and mask, and zxing reads them.
module QrTests {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import opened Domain.Qr
	import Plus.Utf8

	// '#' is a dark module.
	function Picture(rows: seq<string>): seq<bool> {
		if |rows| == 0 then []
		else seq(|rows[0]|, i requires 0 <= i < |rows[0]| => rows[0][i] == '#') + Picture(rows[1..])
	}

	method {:test} test_given_text_when_encoded_then_modules_are_those_of_version_1_at_level_medium()
	{
		// given
		var bytes := Utf8.Encode("SpaceMaker");
		// when
		var code := Encode(bytes);
		// then
		var golden := [
			"#######....#..#######",
			"#.....#..#..#.#.....#",
			"#.###.#.#...#.#.###.#",
			"#.###.#.###...#.###.#",
			"#.###.#.##.##.#.###.#",
			"#.....#.#.#.#.#.....#",
			"#######.#.#.#.#######",
			"........#####........",
			"#.#####..##.#.#####..",
			"####........#.###.###",
			".##..##..#.#.##...##.",
			"#..###.##....#...####",
			"..###.####.#..##.....",
			"........#..###.##.##.",
			"#######...#.##...###.",
			"#.....#.#.####...##.#",
			"#.###.#.##..###.#...#",
			"#.###.#.#...#..#..#..",
			"#.###.#.##.#..#..#...",
			"#.....#..........##..",
			"#######.#.##.......#."
		];
		expect code.Some? && code.value.size == 21, "version 1";
		expect code.value.dark == Picture(golden), "modules";
	}

	method {:test} test_given_address_when_encoded_at_level_low_then_modules_are_the_golden_ones()
	{
		// given
		var bytes := Utf8.Encode("http://10.0.0.5");
		// when
		var code := Encode(bytes, Low);
		// then
		var golden := [
			"#######....##.#######",
			"#.....#...#.#.#.....#",
			"#.###.#...###.#.###.#",
			"#.###.#.#.###.#.###.#",
			"#.###.#.##.#..#.###.#",
			"#.....#..#..#.#.....#",
			"#######.#.#.#.#######",
			".....................",
			"##...###...#....##...",
			"...###..#.....##.###.",
			"......#####.##.#..##.",
			".##..#..#...#..####..",
			"##.####.#..##......#.",
			"........#..#....###.#",
			"#######.###.#..#..##.",
			"#.....#.#.....##.###.",
			"#.###.#...##..#.##.##",
			"#.###.#...#..##.#.#..",
			"#.###.#..#.###.######",
			"#.....#.##..#...#.#..",
			"#######.#...######.#."
		];
		expect code.Some? && code.value.size == 21, "version 1";
		expect code.value.dark == Picture(golden), "modules";
	}

	method {:test} test_given_lengths_at_the_borders_when_encoded_then_the_smallest_version_is_taken()
	{
		// given: the most bytes of versions 1, 9, 10 and 40 at level Low, and one more (table 7 of the standard)
		var cases: seq<(nat, Option<nat>)> :=
			[(0, Some(21)), (17, Some(21)), (18, Some(25)), (230, Some(53)), (231, Some(57)), (2953, Some(177)), (2954, None)];
		for i := 0 to |cases| {
			var (length, size) := cases[i];
			// when
			var code := Encode(seq(length, _ => 97 as uint8), Low);
			// then
			var got := if code.Some? then Some(code.value.size) else None;
			expect got == size, "size for the length";
		}
	}

	method {:test} test_given_each_level_when_asked_for_capacity_then_version_40_holds_the_standard_amount()
	{
		// given: the largest version
		// when
		var capacities := [Capacity(40, Low), Capacity(40, Medium), Capacity(40, Quartile), Capacity(40, High)];
		// then
		expect capacities == [2953, 2331, 1663, 1273], "capacities";
	}

	method {:test} test_given_runs_across_a_row_end_when_drawn_then_each_row_has_its_own_outline()
	{
		// given: two dark modules at the end of the first row and two at the start of the second
		var code := Code(21, seq(441, i => 19 <= i < 23));
		// when
		var svg := ToSvg(code);
		// then
		expect svg ==
			"<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"232\" height=\"232\" viewBox=\"0 0 29 29\"" +
			" shape-rendering=\"crispEdges\"><rect width=\"29\" height=\"29\" fill=\"#fff\"/>" +
			"<path fill=\"#000\" d=\"M23 4h2v1h-2zM4 5h2v1h-2z\"/></svg>", "svg";
	}
}
