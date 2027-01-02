// scrypt (RFC 7914) with the parameters of the Python server (N = 2^14, r = 8, p = 1, 32 bytes), so that the passcode
// file of one version is valid in the other. .NET has no scrypt: ScryptExterns.cs has it.
module Adapters.Scrypt {
	import opened Std.BoundedInts
	import Utf8 = Plus.Utf8
	import Random = Plus.Random

	method Hash(passcode: string, salt: seq<uint8>) returns (hash: seq<uint8>)
		ensures |hash| == 32
	{
		var failed, key := Derive(Utf8.Encode(passcode), salt, 0x4000, 8, 1, 32);
		if failed || |key| != 32 {
			// Only without memory. Random bytes match no passcode, so nobody gets in by this.
			hash := Random.Bytes(32);
		} else {
			hash := key;
		}
	}

	// `failed` for parameters that scrypt does not have, or too little memory.
	method {:extern "ScryptExterns", "Derive"} Derive(password: seq<uint8>, salt: seq<uint8>, n: nat, r: nat, p: nat, length: nat)
		returns (failed: bool, key: seq<uint8>)
}
