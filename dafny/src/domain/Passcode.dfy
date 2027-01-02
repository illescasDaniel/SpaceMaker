// Lockouts after wrong passcodes: 5 failures of one client lock it for 30 s, then 60 s, and so on up to 15 min.
// The time is in milliseconds of a monotonic clock.
module Domain.Passcode {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import Plus.Buffers

	const MostFailures := 5
	const MostClients := 1000
	const FirstLockoutSeconds := 30
	const LongestLockoutSeconds := 900

	datatype Client = Client(address: string, failures: nat, lockouts: nat, lockedUntil: int)
	datatype Attempts = Attempts(clients: seq<Client>)      // oldest first, at most 1000
	datatype Gate = Open | Locked(seconds: nat)             // seconds rounded up, at least 1

	// The seconds of the count-th lockout, counted from 1.
	function LockoutSeconds(count: nat): (r: nat)
		ensures r <= LongestLockoutSeconds
		ensures count >= 1 ==> r >= FirstLockoutSeconds
	{
		match count
		case 0 => 0
		case 1 => FirstLockoutSeconds
		case 2 => 60
		case 3 => 120
		case 4 => 240
		case 5 => 480
		case _ => LongestLockoutSeconds
	}

	// ---------------------------------------------------------------- the table

	function Find(clients: seq<Client>, address: string): (r: Option<Client>)
		ensures r.Some? ==> r.value in clients && r.value.address == address
		ensures r.None? ==> forall c <- clients :: c.address != address
	{
		if |clients| == 0 then None
		else if clients[0].address == address then Some(clients[0])
		else Find(clients[1..], address)
	} by method {
		var n := Buffers.Size(clients);
		assert clients[0..] == clients;
		for i: uint32 := 0 to n
			invariant Find(clients, address) == Find(clients[i..], address)
		{
			assert clients[i..][1..] == clients[i + 1..];
			if clients[i].address == address {
				return Some(clients[i]);
			}
		}
		return None;
	}

	// A client that is not in the table has done nothing.
	function Of(a: Attempts, address: string): Client {
		var found := Find(a.clients, address);
		if found.Some? then found.value else Client(address, 0, 0, 0)
	}

	function Others(clients: seq<Client>, address: string): (r: seq<Client>)
		ensures forall c <- r :: c.address != address
		ensures |r| <= |clients|
	{
		if |clients| == 0 then []
		else (if clients[0].address == address then [] else [clients[0]]) + Others(clients[1..], address)
	} by method {
		var n := Buffers.Size(clients);
		var out := new Buffers.Buffer<Client>();
		assert clients[0..] == clients;
		for i: uint32 := 0 to n
			invariant out.Valid() && fresh(out.Own())
			invariant out.all + Others(clients[i..], address) == Others(clients, address)
		{
			assert clients[i..][1..] == clients[i + 1..];
			if clients[i].address != address {
				out.Put(clients[i]);
			}
		}
		r := out.Contents();
	}

	lemma FindAtEnd(clients: seq<Client>, last: Client)
		requires forall c <- clients :: c.address != last.address
		ensures Find(clients + [last], last.address) == Some(last)
	{
		if |clients| > 0 {
			assert clients[0] in clients;
			assert (clients + [last])[1..] == clients[1..] + [last];
			FindAtEnd(clients[1..], last);
		}
	}

	// ---------------------------------------------------------------- the rules

	predicate IsLocked(client: Client, now: int) {
		client.lockedUntil > now
	}

	function Ask(a: Attempts, address: string, now: int): Gate {
		var client := Of(a, address);
		if IsLocked(client, now) then Locked((client.lockedUntil - now + 999) / 1000) else Open
	}

	// The client after one more failure.
	function After(client: Client, now: int): Client {
		if client.failures + 1 < MostFailures then client.(failures := client.failures + 1)
		else
			var lockouts := client.lockouts + 1;
			Client(client.address, 0, lockouts, now + 1000 * LockoutSeconds(lockouts))
	}

	// The client that failed last is the last to be forgotten.
	function Failed(a: Attempts, address: string, now: int): (r: Attempts)
		ensures |a.clients| <= MostClients ==> |r.clients| <= MostClients
		ensures Of(r, address) == After(Of(a, address), now)
	{
		var others := Others(a.clients, address);
		var all := others + [After(Of(a, address), now)];
		var forgotten := if |all| > MostClients then |all| - MostClients else 0;
		assert all[forgotten..] == others[forgotten..] + [After(Of(a, address), now)];
		FindAtEnd(others[forgotten..], After(Of(a, address), now));
		Attempts(all[forgotten..])
	}

	function Succeeded(a: Attempts, address: string): (r: Attempts)
		ensures |r.clients| <= |a.clients|
		ensures Of(r, address) == Client(address, 0, 0, 0)
	{
		Attempts(Others(a.clients, address))
	}

	// Asks and counts a failure at once, before the slow hash: guesses that arrive together cannot all pass the
	// gate before one of them has failed. A right guess calls Succeeded, which forgets the count.
	function Begin(a: Attempts, address: string, now: int): (r: (Attempts, Gate))
		ensures |a.clients| <= MostClients ==> |r.0.clients| <= MostClients
	{
		var gate := Ask(a, address, now);
		if gate.Locked? then (a, gate) else (Failed(a, address, now), gate)
	}

	// ---------------------------------------------------------------- what follows

	// The failure that makes five locks the client for the whole lockout.
	lemma FifthFailureLocks(a: Attempts, address: string, then_: int, now: int)
		requires Of(a, address).failures == MostFailures - 1
		requires now < then_ + 1000 * LockoutSeconds(Of(a, address).lockouts + 1)
		ensures Ask(Failed(a, address, then_), address, now).Locked?
	{
	}

	// Five failures in a row of a client that had none, at whatever times.
	lemma FiveFailuresLock(a: Attempts, address: string, t1: int, t2: int, t3: int, t4: int, t5: int, now: int)
		requires Of(a, address).failures == 0
		requires now < t5 + 1000 * FirstLockoutSeconds
		ensures var failed := Failed(Failed(Failed(Failed(a, address, t1), address, t2), address, t3), address, t4);
			Ask(Failed(failed, address, t5), address, now).Locked?
	{
		var a1 := Failed(a, address, t1);
		var a2 := Failed(a1, address, t2);
		var a3 := Failed(a2, address, t3);
		var a4 := Failed(a3, address, t4);
		assert Of(a1, address).failures == 1;
		assert Of(a2, address).failures == 2;
		assert Of(a3, address).failures == 3;
		assert Of(a4, address).failures == 4;
		FifthFailureLocks(a4, address, t5, now);
	}

	// How many of the guesses of one client, made at these times, get tested.
	ghost function Tested(a: Attempts, address: string, times: seq<int>): nat
		decreases |times|
	{
		if |times| == 0 then 0
		else
			var (next, gate) := Begin(a, address, times[0]);
			(if gate.Open? then 1 else 0) + Tested(next, address, times[1..])
	}

	// How many more guesses can be tested before `end`.
	ghost function Room(client: Client, end: int): nat {
		if client.lockedUntil >= end then 0
		else if client.failures < MostFailures then MostFailures - client.failures
		else 0
	}

	// Guesses of one client within 30 s, in any order and however many: at most 5 are tested.
	// Not covered: 1000 other clients in between make the table forget this one.
	lemma AtMostFiveTested(a: Attempts, address: string, start: int, times: seq<int>)
		requires Of(a, address).failures < MostFailures
		requires forall t <- times :: start <= t < start + 1000 * FirstLockoutSeconds
		ensures Tested(a, address, times) <= Room(Of(a, address), start + 1000 * FirstLockoutSeconds) <= MostFailures
		decreases |times|
	{
		var end := start + 1000 * FirstLockoutSeconds;
		if |times| > 0 {
			var now := times[0];
			assert now in times;
			var (next, gate) := Begin(a, address, now);
			assert Of(next, address).failures < MostFailures;
			assert Room(Of(next, address), end) + (if gate.Open? then 1 else 0) <= Room(Of(a, address), end);
			assert forall t <- times[1..] :: t in times;
			AtMostFiveTested(next, address, start, times[1..]);
		}
	}
}
