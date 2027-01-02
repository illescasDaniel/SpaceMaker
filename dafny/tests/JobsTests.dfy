// The life of a job: pause, resume and stop while files are on their way.
module JobsTests {
	import opened Domain.Jobs

	// A running job of a worker with so many files on their way.
	function Busy(inFlight: nat): Job { Job(Running, 0, 9, inFlight, false, true) }

	method {:test} test_given_two_files_on_their_way_when_paused_then_paused_after_the_second() {
		// given
		var job := Pause(Busy(2));
		expect job.phase == Running && job.pausing;
		expect Next(job) == (job, Wait);
		// when
		job := FileDone(job, true);
		// then
		expect job.phase == Running && job.pausing && job.inFlight == 1;
		job := FileDone(job, false);
		expect job.phase == Paused && !job.pausing && job.inFlight == 0 && job.completed == 1;
		expect Next(job) == (job, Wait);
	}

	method {:test} test_given_nothing_on_its_way_when_paused_then_paused_at_once() {
		var job := Pause(Busy(0));
		expect job.phase == Paused && !job.pausing;
	}

	method {:test} test_given_a_pause_that_waits_when_resumed_then_the_file_that_ends_does_not_pause() {
		var job := Resume(Pause(Busy(1)));
		job := FileDone(job, true);
		expect job.phase == Running && !job.pausing;
		expect Next(job).1 == Go;
	}

	method {:test} test_given_a_pause_that_waits_when_stopped_then_stopping_until_the_worker_ends() {
		// given
		var job := Stop(Pause(Busy(1)));
		expect job.phase == Stopped && job.IsStopping() && !job.CanStart();
		// when
		job := FileDone(job, true);
		// then
		expect job.phase == Stopped && job.completed == 1;
		job := Finish(job, false);
		expect job.phase == Stopped && !job.IsStopping() && job.CanStart();
	}

	method {:test} test_given_a_stopped_job_when_paused_or_resumed_then_it_stays_stopped() {
		var job := Stop(Busy(1));
		expect Resume(job) == job;
		expect Pause(job) == job;
		expect Next(job) == (job, End);
	}

	method {:test} test_given_a_job_that_is_over_when_told_anything_then_nothing_changes() {
		var over := [Fresh, Finish(Busy(0), false), Finish(Busy(0), true)];
		for i := 0 to |over| {
			expect Pause(over[i]) == over[i];
			expect Resume(over[i]) == over[i];
			expect Stop(over[i]) == over[i];
		}
	}

	method {:test} test_given_a_paused_job_when_its_worker_ends_then_done_or_failed() {
		var job := Pause(Busy(0));
		expect Finish(job, false).phase == Done;
		expect Finish(job, true).phase == Failed;
		expect Finish(Stop(job), true).phase == Failed;
	}

	method {:test} test_given_no_file_on_its_way_when_one_is_done_then_the_count_does_not_go_below_zero() {
		var job := FileDone(Busy(0), true);
		expect job.inFlight == 0 && job.completed == 1;
	}

	method {:test} test_given_a_new_start_when_the_last_run_was_counted_then_all_counts_are_zero() {
		var job := Start(Job(Done, 7, 7, 3, true, false), true);
		expect job == Job(Running, 0, 0, 0, false, true);
	}

	method {:test} test_given_counts_when_asking_the_percent_then_rounded_down_and_at_most_100() {
		var cases := [(0, 0, 0), (5, 0, 0), (0, 3, 0), (1, 3, 33), (2, 3, 66), (999, 1000, 99), (3, 3, 100), (4, 3, 100)];
		for i := 0 to |cases| {
			var percent := Job(Running, cases[i].0, cases[i].1, 0, false, false).Percent();
			expect percent == cases[i].2;
		}
	}

	method {:test} test_given_sizes_when_asking_whether_the_file_may_go_then_only_equal_and_not_empty() {
		var cases := [(0, 0, false), (1, 0, false), (0, 1, false), (5, 4, false), (4, 5, false), (5, 5, true)];
		for i := 0 to |cases| {
			expect MayDeleteSource(cases[i].0, cases[i].1) == cases[i].2;
			expect IsHere(cases[i].0, cases[i].1) == cases[i].2;
		}
	}
}
