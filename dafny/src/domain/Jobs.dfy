// A job that handles files one after the other, and can be paused, resumed and stopped between them: the photo backup (Wi-Fi
// and USB) and the USB file transfer. Requests change it through these functions, and so does the thread that does the work.
module Domain.Jobs {
	datatype Phase = Idle | Running | Paused | Done | Stopped | Failed

	datatype Job = Job(
		phase: Phase,
		completed: nat,
		total: nat,
		inFlight: nat,      // files on their way: uploads, or the one that the worker has
		pausing: bool,      // pause when the files on their way are done
		working: bool)      // a thread has this job, also when it was told to stop and has not noticed yet
	{
		predicate IsActive() { phase.Running? || phase.Paused? }

		predicate CanStart() { !IsActive() && !working }

		// Told to stop, but still busy with a file.
		predicate IsStopping() { phase.Stopped? && working }

		function Percent(): nat { if total == 0 then 0 else if completed >= total then 100 else completed * 100 / total }
	}

	const Fresh := Job(Idle, 0, 0, 0, false, false)

	// What a worker does before the next file.
	datatype Turn = Go | Wait | End

	function Start(job: Job, hasWorker: bool): Job { Job(Running, 0, 0, 0, false, hasWorker) }

	function Found(job: Job, total: nat): Job { job.(total := total) }

	// Asks for the next file. Only Go counts one as on its way.
	function Next(job: Job): (r: (Job, Turn))
		ensures r.1.Go? <==> job.phase.Running? && !job.pausing
		ensures !r.1.Go? ==> r.0 == job
	{
		if job.phase.Running? && !job.pausing then (job.(inFlight := job.inFlight + 1), Go)
		else if job.IsActive() then (job, Wait)
		else (job, End)
	}

	// A file that was on its way is done: copied, or there already (`counts`), or not wanted.
	function FileDone(job: Job, counts: bool): (r: Job)
		ensures r.phase == job.phase || (job.phase.Running? && r.phase.Paused?)
	{
		var left := if job.inFlight == 0 then 0 else job.inFlight - 1;
		var completed := if counts then job.completed + 1 else job.completed;
		var pauses := job.phase.Running? && job.pausing && left == 0;
		job.(
			inFlight := left,
			completed := completed,
			phase := if pauses then Paused else job.phase,
			pausing := job.pausing && !pauses)
	}

	// Nothing on its way: paused now. Otherwise when that is done.
	function Pause(job: Job): Job {
		if !job.phase.Running? then job
		else if job.inFlight == 0 then job.(phase := Paused, pausing := false)
		else job.(pausing := true)
	}

	function Resume(job: Job): Job {
		if job.IsActive() then job.(phase := Running, pausing := false) else job
	}

	function Stop(job: Job): (r: Job)
		ensures !r.IsActive()
		ensures Next(r).1.End?
	{
		if job.IsActive() then job.(phase := Stopped, pausing := false) else job
	}

	// The worker is gone. What it was told meanwhile stays: a job that was stopped is not Done.
	function Finish(job: Job, failed: bool): (r: Job)
		ensures !r.working && !r.IsActive()
		ensures job.phase.Stopped? && !failed ==> r.phase.Stopped?
	{
		var phase := if failed then Failed else if job.IsActive() then Done else job.phase;
		job.(phase := phase, inFlight := 0, pausing := false, working := false)
	}

	function PhaseName(phase: Phase): string {
		match phase
		case Idle => "idle"
		case Running => "running"
		case Paused => "paused"
		case Done => "done"
		case Stopped => "stopped"
		case Failed => "error"
	}

	// Move: the file on the phone may go only when it is certain that all of it is here.
	predicate MayDeleteSource(onPhone: nat, here: nat) { onPhone > 0 && onPhone == here }

	// A file that is here already with the same size is not copied again.
	predicate IsHere(onPhone: nat, here: nat) { onPhone > 0 && onPhone == here }
}
