// The vectors of RFC 7914 (without the one that needs 1 GB) and some that Python's hashlib.scrypt made.
module ScryptTests {
	import opened Std.BoundedInts
	import Scrypt = Adapters.Scrypt
	import Utf8 = Plus.Utf8
	import Hex = Plus.Hex

	datatype Vector = Vector(passcode: string, salt: string, n: nat, r: nat, p: nat, length: nat, key: string)

	method {:test} TestDeriveMatchesTheVectors() {
		var vectors := [
			Vector("", "", 16, 1, 1, 64,
				"77d6576238657b203b19ca42c18a0497f16b4844e3074ae8dfdffa3fede21442fcd0069ded0948f8326a753a0fc81f17e8d3e0fb2e0d3628cf35e20c38d18906"),
			Vector("password", "NaCl", 1024, 8, 16, 64,
				"fdbabe1c9d3472007856e7190d01e9fe7c6ad7cbc8237830e77376634b3731622eaf30d92e22a3886ff109279d9830dac727afb94a83ee6d8360cbdfa2cc0640"),
			Vector("pleaseletmein", "SodiumChloride", 16384, 8, 1, 64,
				"7023bdcb3afd7348461c06cd81fd38ebfda8fbba904f8e3ea9b543f6545da1f2d5432955613f0fcf62d49705242a9af9e61e85dc0d651e40dfcf017b45575887"),
			Vector("contraseña 🔑 ñ", "0123456789abcdef", 16384, 8, 1, 32,
				"885b57c850df004cb5370099de13cd88991c478a3d5b9ce1fb257623026d404c"),
			Vector("abc", "s", 16, 2, 3, 20,
				"62daee3bc38d1fa31e734b67e23e654f825936f8")
		];
		for i := 0 to |vectors| {
			var v := vectors[i];
			var failed, key := Scrypt.Derive(Utf8.Encode(v.passcode), Utf8.Encode(v.salt), v.n, v.r, v.p, v.length);
			expect !failed;
			expect Hex.OfBytes(key) == v.key, v.passcode;
		}
	}

	// What the Python server stores for the passcode 1234 with this salt.
	method {:test} TestHashIsTheOneOfPython() {
		var salt: seq<uint8> := [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15];
		var hash := Scrypt.Hash("1234", salt);
		expect Hex.OfBytes(hash) == "58dfbceef3ed18ee28d5fc04b6d96828d230b6a199aa7b1f91209634986ba4c8";
	}

	method {:test} TestParametersThatScryptDoesNotHave() {
		var failed, key := Scrypt.Derive([], [], 1000, 8, 1, 32);
		expect failed;
		failed, key := Scrypt.Derive([], [], 16, 0, 1, 32);
		expect failed;
		failed, key := Scrypt.Derive([], [], 0x4000_0000, 8, 1, 32);
		expect failed;
	}
}
