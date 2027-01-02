// The passcode that devices of the network need. Without one, whoever has the link of a page can use it.
module Application.Access {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import Plus.Hash
	import Plus.Random
	import Plus.Utf8
	import Plus.Scrypt
	import Adapters.Store
	import Domain.Passcode
	import opened Engine
	import opened Problems
	import opened Domain.Kept
	import opened State

	const Shortest := 4

	method SetPasscode(engine: Engine, passcode: string) returns (r: Result<(), Problem>) {
		if |passcode| < Shortest { return Failure(Wrong("passcode must be at least 4 characters")); }
		var salt := Random.Bytes(Store.SaltLength);
		var hash := HashOf(passcode, salt);
		if hash.Failure? { return Failure(Broken(hash.error)); }
		var secret := Random.Bytes(Store.KeyLength);
		var changed := engine.ChangeLock(Some(Store.LockOf(salt, hash.value, secret)));
		return if changed.Failure? then Failure(Broken(changed.error)) else Success(());
	}

	// With the parameters of the Python server, so that the passcode file of one is valid in the other.
	method HashOf(passcode: string, salt: seq<uint8>) returns (r: Result<seq<uint8>, string>)
		ensures r.Success? ==> |r.value| == 32
	{
		r := Scrypt.Derive(Utf8.Encode(passcode), salt, 0x4000, 8, 1, 32);
	}

	method ClearPasscode(engine: Engine) returns (r: Result<(), Problem>) {
		var changed := engine.ChangeLock(None);
		return if changed.Failure? then Failure(Broken(changed.error)) else Success(());
	}

	predicate HasLogin(app: App, login: Option<string>) {
		app.security.lock.Some? && login.Some? && Hash.SameText(app.security.lock.value.login, login.value)
	}

	datatype Guess = ByPasscode(passcode: string) | ByLink(token: string)

	// `login` is for the cookie; there is none when there is no passcode.
	datatype Outcome = Unlocked(login: Option<string>) | NotRight | LockedOut(seconds: nat)

	function Ask(app: App, address: string, now: nat): (App, (Option<Lock>, Passcode.Gate)) {
		if app.security.lock.None? then (app, (None, Passcode.Open))
		else
			var (attempts, gate) := Passcode.Begin(app.security.attempts, address, now);
			(app.(security := app.security.(attempts := attempts)), (app.security.lock, gate))
	}

	// A guess counts as a failure before it is looked at, so that many at the same time are not more than that many.
	method Unlock(engine: Engine, address: string, guess: Guess) returns (outcome: Outcome) {
		var now := Milliseconds();
		var asked := engine.Quietly((app: App) => Ask(app, address, now));
		var (lock, gate) := asked;
		if lock.None? { return Unlocked(None); }
		if gate.Locked? { return LockedOut(gate.seconds); }
		var isRight := IsRight(lock.value, guess);
		if !isRight { return NotRight; }
		engine.Set((app: App) =>
			app.(security := app.security.(attempts := Passcode.Succeeded(app.security.attempts, address))));
		return Unlocked(Some(lock.value.login));
	}

	method IsRight(lock: Lock, guess: Guess) returns (isRight: bool) {
		match guess {
			case ByLink(token) => return Hash.SameText(lock.link, token);
			case ByPasscode(passcode) =>
				var hash := HashOf(passcode, lock.salt);
				return hash.Success? && Hash.SameSecret(hash.value, lock.hash);
		}
	}
}
