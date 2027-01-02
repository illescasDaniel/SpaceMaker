// scrypt as RFC 7914 describes it: PBKDF2-HMAC-SHA256 of .NET, and ROMix with Salsa20/8 here. The externs of Scrypt.dfy.
public static class ScryptExterns {
	private const long MostMemory = 1L << 30;

	public static void Derive(Dafny.ISequence<byte> password, Dafny.ISequence<byte> salt,
		System.Numerics.BigInteger n, System.Numerics.BigInteger r, System.Numerics.BigInteger p, System.Numerics.BigInteger length,
		out bool failed, out Dafny.ISequence<byte> key) {
		failed = true;
		key = Dafny.Sequence<byte>.Empty;
		// N is a power of two; the limits keep every size below in an int.
		if (n < 2 || n > MostMemory || !n.IsPowerOfTwo || r < 1 || r > MostMemory || p < 1 || p > MostMemory) { return; }
		if (128 * r * n > MostMemory || 128 * r * p > MostMemory || length < 1 || length > MostMemory) { return; }
		try {
			byte[] passwordBytes = password.CloneAsArray();
			byte[] blocks = Pbkdf2(passwordBytes, salt.CloneAsArray(), 128 * (int)r * (int)p);
			Mix(blocks, (int)n, (int)r, (int)p);
			key = Dafny.Sequence<byte>.FromArray(Pbkdf2(passwordBytes, blocks, (int)length));
			failed = false;
		} catch (System.Exception) {
			// Only too little memory gets here; `failed` says so.
		}
	}

	private static byte[] Pbkdf2(byte[] password, byte[] salt, int length) {
		return System.Security.Cryptography.Rfc2898DeriveBytes.Pbkdf2(
			password, salt, 1, System.Security.Cryptography.HashAlgorithmName.SHA256, length);
	}

	// ROMix over each of the p blocks of 128 * r bytes.
	private static void Mix(byte[] blocks, int n, int r, int p) {
		int words = 32 * r;
		uint[] table = System.GC.AllocateUninitializedArray<uint>(n * words);
		uint[] x = new uint[words];
		uint[] y = new uint[words];
		for (int block = 0; block < p; block++) {
			System.Span<byte> bytes = new System.Span<byte>(blocks, block * 4 * words, 4 * words);
			for (int i = 0; i < words; i++) { x[i] = System.Buffers.Binary.BinaryPrimitives.ReadUInt32LittleEndian(bytes.Slice(4 * i)); }
			// n is even, so two steps at a time leave the result in x again.
			for (int i = 0; i < n; i += 2) {
				System.Array.Copy(x, 0, table, i * words, words);
				BlockMix(x, y);
				System.Array.Copy(y, 0, table, (i + 1) * words, words);
				BlockMix(y, x);
			}
			for (int i = 0; i < n; i += 2) {
				Xor(x, table, (int)(x[words - 16] & (uint)(n - 1)) * words);
				BlockMix(x, y);
				Xor(y, table, (int)(y[words - 16] & (uint)(n - 1)) * words);
				BlockMix(y, x);
			}
			for (int i = 0; i < words; i++) { System.Buffers.Binary.BinaryPrimitives.WriteUInt32LittleEndian(bytes.Slice(4 * i), x[i]); }
		}
	}

	private static void Xor(uint[] target, uint[] table, int from) {
		for (int i = 0; i < target.Length; i++) { target[i] ^= table[from + i]; }
	}

	// Each part of 16 words goes through Salsa20/8 together with the one before; the even parts come first in the output.
	private static void BlockMix(uint[] input, uint[] output) {
		int parts = input.Length / 16;
		System.Span<uint> state = stackalloc uint[16];
		new System.ReadOnlySpan<uint>(input, input.Length - 16, 16).CopyTo(state);
		for (int part = 0; part < parts; part++) {
			for (int i = 0; i < 16; i++) { state[i] ^= input[16 * part + i]; }
			Salsa(state);
			state.CopyTo(new System.Span<uint>(output, 16 * (part / 2 + (part % 2) * (parts / 2)), 16));
		}
	}

	private static void Salsa(System.Span<uint> state) {
		uint x0 = state[0], x1 = state[1], x2 = state[2], x3 = state[3], x4 = state[4], x5 = state[5], x6 = state[6], x7 = state[7];
		uint x8 = state[8], x9 = state[9], x10 = state[10], x11 = state[11], x12 = state[12], x13 = state[13], x14 = state[14], x15 = state[15];
		// Eight rounds: four times the columns, then the rows.
		for (int round = 0; round < 8; round += 2) {
			Quarter(ref x0, ref x4, ref x8, ref x12);
			Quarter(ref x5, ref x9, ref x13, ref x1);
			Quarter(ref x10, ref x14, ref x2, ref x6);
			Quarter(ref x15, ref x3, ref x7, ref x11);
			Quarter(ref x0, ref x1, ref x2, ref x3);
			Quarter(ref x5, ref x6, ref x7, ref x4);
			Quarter(ref x10, ref x11, ref x8, ref x9);
			Quarter(ref x15, ref x12, ref x13, ref x14);
		}
		state[0] += x0; state[1] += x1; state[2] += x2; state[3] += x3; state[4] += x4; state[5] += x5; state[6] += x6; state[7] += x7;
		state[8] += x8; state[9] += x9; state[10] += x10; state[11] += x11; state[12] += x12; state[13] += x13; state[14] += x14; state[15] += x15;
	}

	[System.Runtime.CompilerServices.MethodImpl(System.Runtime.CompilerServices.MethodImplOptions.AggressiveInlining)]
	private static void Quarter(ref uint a, ref uint b, ref uint c, ref uint d) {
		b ^= System.Numerics.BitOperations.RotateLeft(a + d, 7);
		c ^= System.Numerics.BitOperations.RotateLeft(b + a, 9);
		d ^= System.Numerics.BitOperations.RotateLeft(c + b, 13);
		a ^= System.Numerics.BitOperations.RotateLeft(d + c, 18);
	}
}
