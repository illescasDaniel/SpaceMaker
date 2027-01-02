// Lockouts: after 5 failures, longer each time, and forgotten after a right passcode.
module PasscodeTests {
	import opened Domain.Passcode
	import Plus.Format

	method FailTimes(a: Attempts, address: string, now: int, count: nat) returns (r: Attempts) {
		r := a;
		for i := 0 to count {
			r := Failed(r, address, now);
		}
	}

	method {:test} test_given_four_failures_when_asking_then_open_and_the_fifth_locks_30_seconds() {
		var four := FailTimes(Attempts([]), "a", 1000, 4);
		expect Ask(four, "a", 1000) == Open;
		var five := Failed(four, "a", 1000);
		expect Ask(five, "a", 1000) == Locked(30);
		expect Ask(five, "a", 1001) == Locked(30);
		expect Ask(five, "a", 30999) == Locked(1);
		expect Ask(five, "a", 31000) == Open;
		expect Ask(five, "b", 1000) == Open;
	}

	method {:test} test_given_repeated_lockouts_when_asking_then_doubled_up_to_900_seconds() {
		var a := Attempts([]);
		var seconds := [30, 60, 120, 240, 480, 900, 900];
		for i := 0 to |seconds| {
			a := FailTimes(a, "a", 0, 5);
			expect Ask(a, "a", 0) == Locked(seconds[i]);
		}
	}

	method {:test} test_given_a_right_passcode_when_succeeding_then_forgotten() {
		var five := FailTimes(Attempts([]), "a", 0, 5);
		var after := Succeeded(five, "a");
		expect after == Attempts([]);
	}

	method {:test} test_given_guesses_that_arrive_together_when_beginning_then_five_are_tested() {
		var a := Attempts([]);
		var open := 0;
		for i := 0 to 20 {
			var (next, gate) := Begin(a, "a", i);
			a := next;
			if gate.Open? {
				open := open + 1;
			}
		}
		expect open == 5;
	}

	method {:test} test_given_more_than_1000_clients_when_failing_then_the_oldest_is_forgotten() {
		var a := Attempts([]);
		for i := 0 to 1001 {
			a := Failed(a, Format.Nat(i), 0);
		}
		expect |a.clients| == 1000;
		expect a.clients[0].address == "1" && a.clients[999].address == "1000";
	}
}
