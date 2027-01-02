// The list of a transfers session: files that the PC shares where they are, folders as zips, and what phones send. This is
// all of its rules, as steps from one state to the next. What a step wants to have done on disk is in its result.
//
// Three rules hold by construction:
//   - A step can only ask to delete a `Scrap`, which is something in the staging folder. A file of the user is never in there.
//   - Names are given in the same step that adds an item, so two that arrive at the same moment cannot get the same one.
//   - Zips and saves start in one place, `Dispatch`, which counts them.
module Domain.Sharing {
	import opened Std.Wrappers
	import opened Std.BoundedInts
	import Plus.Buffers
	import opened Names

	datatype Origin = Pc | Phone

	datatype Failure = ZipFailed | NoSpace(needed: nat)

	datatype Build = Preparing | Built | Broken(failure: Failure)

	datatype Kind =
		| File
		| Message(preview: string, isCut: bool)
		// A zip of a folder: one of the PC (`isShared`), or one in staging with the files that a phone sent.
		| FolderZip(folder: string, isShared: bool, files: nat, bytes: nat, build: Build)

	datatype SaveFailure = NotWritable | NoRoom | Unknown

	// The copy of an item in the save folder.
	datatype Save =
		| NotSaved
		| Waiting                                          // came while auto-save was off
		| Queued
		| Saving(done: nat, total: nat, isCancelled: bool)
		| Saved(path: string, total: nat)
		| SaveFailed(why: SaveFailure, total: nat)
		| Cancelled(isWaiting: bool, total: nat)

	datatype Item = Item(
		id: string,
		name: string,
		source: string,          // where its bytes are
		owned: bool,             // in staging, and goes with the session. Otherwise a file of the user, which is only read
		hash: Option<string>,    // known for messages; others are hashed when their name is taken
		kind: Kind,
		origin: Origin,
		save: Save)
	{
		predicate IsReady() { kind.FolderZip? ==> kind.build.Built? }
		predicate IsPreparing() { kind.FolderZip? && kind.build.Preparing? }
		predicate IsBroken() { kind.FolderZip? && kind.build.Broken? }
	}

	// Something in the staging folder, by its name there.
	datatype Scrap = Scrap(staging: string, leaf: string) {
		function Path(): string { staging + "/" + leaf }
	}

	datatype Session = Session(token: string, staging: string, items: seq<Item>)

	// The one zip that is being made.
	datatype Building = Building(id: string, done: nat, total: nat)

	// `building` and `saving` are not parts of the session: that work can still be busy when the session has ended.
	datatype Sharing = Sharing(session: Option<Session>, building: Option<Building>, saving: nat)

	const Nothing := Sharing(None, None, 0)
	const MostSaves: nat := 2

	// What a thread has to do next, as `Dispatch` gives it out.
	datatype Work =
		| MakeZip(id: string, staging: string, folder: string)
		| CopyOut(id: string, source: string, name: string)

	// ---------------------------------------------------------------- what always holds

	ghost predicate DifferentNames(items: seq<Item>) {
		forall i, j | 0 <= i < j < |items| :: items[i].name != items[j].name
	}

	ghost predicate DifferentIds(items: seq<Item>) {
		forall i, j | 0 <= i < j < |items| :: items[i].id != items[j].id
	}

	ghost predicate IsSound(item: Item, staging: string) {
		&& IsName(item.id)
		&& IsName(item.name)
		&& (item.owned ==> item.source == Scrap(staging, item.id).Path())
		&& (item.kind.FolderZip? ==> item.owned)
	}

	ghost predicate AllSound(items: seq<Item>, staging: string) {
		forall i | 0 <= i < |items| :: IsSound(items[i], staging)
	}

	ghost predicate ValidSession(s: Session) {
		DifferentNames(s.items) && DifferentIds(s.items) && AllSound(s.items, s.staging)
	}

	ghost predicate Valid(w: Sharing) {
		&& (w.session.Some? ==> ValidSession(w.session.value))
		&& w.saving <= MostSaves
	}

	// ---------------------------------------------------------------- looking

	// The first item with the property, or none. Every step looks through the list with this, while all others wait.
	function Find(items: seq<Item>, p: Item -> bool): (r: Option<nat>)
		ensures r.Some? ==> r.value < |items| && p(items[r.value])
		ensures r.None? ==> forall i | 0 <= i < |items| :: !p(items[i])
	{
		FindFrom(items, p, 0)
	} by method {
		var n := Buffers.Size(items);
		for i: uint32 := 0 to n
			invariant forall j | 0 <= j < i as int :: !p(items[j])
			invariant FindFrom(items, p, i as nat) == FindFrom(items, p, 0)
		{
			if p(items[i]) {
				return Some(i as nat);
			}
		}
		return None;
	}

	ghost function FindFrom(items: seq<Item>, p: Item -> bool, i: nat): (r: Option<nat>)
		requires i <= |items|
		requires forall j | 0 <= j < i :: !p(items[j])
		ensures r.Some? ==> r.value < |items| && p(items[r.value])
		ensures r.None? ==> forall j | 0 <= j < |items| :: !p(items[j])
		decreases |items| - i
	{
		if i == |items| then None
		else if p(items[i]) then Some(i)
		else FindFrom(items, p, i + 1)
	}

	function ItemOf(w: Sharing, id: string): (r: Option<Item>)
		ensures r.Some? ==> w.session.Some? && r.value in w.session.value.items && r.value.id == id
	{
		if w.session.None? then None
		else
			var items := w.session.value.items;
			match Find(items, (item: Item) => item.id == id)
			case Some(i) => Some(items[i])
			case None => None
	}

	// ---------------------------------------------------------------- changing one item

	// What an item can become without touching a rule above: its name, its file and its owner stay.
	predicate SameThing(a: Item, b: Item) {
		a == b.(kind := a.kind, save := a.save) && a.kind.FolderZip? == b.kind.FolderZip?
	}

	lemma SameThingsKeepTheRules(before: seq<Item>, after: seq<Item>, staging: string)
		requires |before| == |after|
		requires forall i | 0 <= i < |before| :: SameThing(after[i], before[i])
		requires DifferentNames(before) && DifferentIds(before) && AllSound(before, staging)
		ensures DifferentNames(after) && DifferentIds(after) && AllSound(after, staging)
	{
		forall i | 0 <= i < |after|
			ensures after[i].name == before[i].name && after[i].id == before[i].id && IsSound(after[i], staging)
		{
			assert SameThing(after[i], before[i]);
		}
	}

	function Change(w: Sharing, id: string, change: Item -> Item): (r: Sharing)
		requires forall item: Item :: SameThing(change(item), item)
		ensures Valid(w) ==> Valid(r)
		ensures r.building == w.building && r.saving == w.saving && r.session.Some? == w.session.Some?
		ensures w.session.Some? ==> r.session.value.staging == w.session.value.staging
	{
		if w.session.None? then w
		else
			var s := w.session.value;
			match Find(s.items, (item: Item) => item.id == id)
			case None => w
			case Some(i) =>
				var items := s.items[i := change(s.items[i])];
				assert ValidSession(s) ==> ValidSession(s.(items := items)) by {
					assert SameThing(change(s.items[i]), s.items[i]);
					if ValidSession(s) { SameThingsKeepTheRules(s.items, items, s.staging); }
				}
				w.(session := Some(s.(items := items)))
	}

	function ChangeAll(w: Sharing, change: Item -> Item): (r: Sharing)
		requires forall item: Item :: SameThing(change(item), item)
		ensures Valid(w) ==> Valid(r)
		ensures r.building == w.building && r.saving == w.saving
	{
		if w.session.None? then w
		else
			var s := w.session.value;
			var items := seq(|s.items|, i requires 0 <= i < |s.items| => change(s.items[i]));
			assert ValidSession(s) ==> ValidSession(s.(items := items)) by {
				assert forall i | 0 <= i < |items| :: items[i] == change(s.items[i]) && SameThing(change(s.items[i]), s.items[i]);
				if ValidSession(s) { SameThingsKeepTheRules(s.items, items, s.staging); }
			}
			w.(session := Some(s.(items := items)))
	}

	function WithSave(item: Item, save: Save): Item { item.(save := save) }

	function WithBuild(item: Item, build: Build): Item {
		if item.kind.FolderZip? then item.(kind := item.kind.(build := build)) else item
	}

	// ---------------------------------------------------------------- the session

	function Begin(w: Sharing, token: string, staging: string): (r: Sharing)
		ensures Valid(w) ==> Valid(r)
	{
		w.(session := Some(Session(token, staging, [])))
	}

	function Leave(w: Sharing): (r: Sharing)
		ensures Valid(w) ==> Valid(r)
		ensures r.session.None?
	{
		w.(session := None)
	}

	// ---------------------------------------------------------------- adding

	datatype Draft = Draft(
		id: string,
		name: string,
		inPlace: Option<string>,   // the path of a file of the user; otherwise the bytes are in staging, under the id
		hash: Option<string>,
		kind: Kind,
		origin: Origin)
	{
		ghost predicate Valid() { IsName(id) && IsName(name) && (kind.FolderZip? ==> inPlace.None?) }
	}

	datatype Placed =
		| Ended
		| Added(item: Item)
		| Duplicate(item: Item)
		// Its name is taken: call again with the hash of the draft, or of that item (`known`; None when it cannot be read).
		| NeedsHash
		| NeedsHashOf(item: Item)

	// The same thing once more, whatever its name.
	predicate IsSame(draft: Draft, item: Item) {
		|| item.id == draft.id
		|| (draft.inPlace.Some? && item.kind.File? && !item.owned && item.source == draft.inPlace.value)
		|| (draft.kind.FolderZip? && draft.kind.isShared && item.kind.FolderZip? && item.kind.isShared && item.kind.folder == draft.kind.folder)
		|| (draft.kind.Message? && item.kind.Message? && draft.hash.Some? && item.hash == draft.hash)
	}

	function Place(w: Sharing, draft: Draft, known: map<string, Option<string>>, autoSave: bool): (r: (Sharing, Placed))
		requires draft.Valid()
		ensures Valid(w) ==> Valid(r.0)
		ensures !r.1.Added? ==> r.0 == w
		ensures r.1.Added? ==> r.1.item.id == draft.id && r.1.item.owned == draft.inPlace.None?
		ensures r.1.NeedsHash? ==> draft.hash.None?
		ensures r.1.NeedsHashOf? ==> r.1.item.id !in known && r.1.item.hash.None?
	{
		if w.session.None? then (w, Ended)
		else
			var s := w.session.value;
			match Find(s.items, (item: Item) => IsSame(draft, item))
			case Some(i) => (w, Duplicate(s.items[i]))
			case None =>
				match Find(s.items, (item: Item) => item.name == draft.name)
				case None => Append(w, draft, draft.name, autoSave)
				case Some(i) =>
					var other := s.items[i];
					var otherHash := if other.hash.Some? then other.hash else if other.id in known then known[other.id] else None;
					// A zip has other bytes each time that it is made, so it is never compared.
					if draft.kind.FolderZip? || other.kind.FolderZip? then
						Append(w, draft, FreeName(s.items, draft.name), autoSave)
					else if draft.hash.None? then (w, NeedsHash)
					else if other.hash.None? && other.id !in known then (w, NeedsHashOf(other))
					else if otherHash == draft.hash then (w, Duplicate(other))
					else Append(w, draft, FreeName(s.items, draft.name), autoSave)
	}

	function NamesOf(items: seq<Item>): (r: set<string>)
		ensures forall i | 0 <= i < |items| :: items[i].name in r
	{
		set item <- items :: item.name
	}

	function FreeName(items: seq<Item>, name: string): (r: string)
		requires IsName(name)
		ensures IsName(r)
		ensures forall i | 0 <= i < |items| :: items[i].name != r
	{
		NextFree(name, NamesOf(items))
	}

	function Append(w: Sharing, draft: Draft, name: string, autoSave: bool): (r: (Sharing, Placed))
		requires w.session.Some? && draft.Valid() && IsName(name)
		requires forall i | 0 <= i < |w.session.value.items| ::
			w.session.value.items[i].name != name && w.session.value.items[i].id != draft.id
		ensures Valid(w) ==> Valid(r.0)
		ensures r.1.Added? && r.1.item.id == draft.id && r.1.item.owned == draft.inPlace.None?
	{
		var s := w.session.value;
		var source := if draft.inPlace.Some? then draft.inPlace.value else Scrap(s.staging, draft.id).Path();
		var made := Item(draft.id, name, source, draft.inPlace.None?, draft.hash, draft.kind, draft.origin, NotSaved);
		var item := if made.IsReady() then Arrived(made, autoSave) else made;
		(w.(session := Some(s.(items := s.items + [item]))), Added(item))
	}

	// What comes from a phone is saved by itself, or waits for a click. What the PC shares is on the PC already.
	function Arrived(item: Item, autoSave: bool): Item {
		if item.origin.Pc? then item else item.(save := if autoSave then Queued else Waiting)
	}

	// Takes an item off the list, when it is broken or its file is gone.
	function Remove(w: Sharing, id: string): (r: Sharing)
		ensures Valid(w) ==> Valid(r)
	{
		if w.session.None? then w
		else
			var s := w.session.value;
			match Find(s.items, (item: Item) => item.id == id)
			case None => w
			case Some(i) => w.(session := Some(s.(items := s.items[..i] + s.items[i + 1..])))
	}

	// What is left of an item in staging.
	function ScrapsOf(staging: string, item: Item): seq<Scrap> {
		if !item.owned then []
		else [Scrap(staging, item.id)] + (if item.kind.FolderZip? && !item.kind.isShared then [PartsOf(staging, item.id)] else [])
	}

	// The folder for the files of a folder that a phone sends.
	function PartsOf(staging: string, id: string): Scrap { Scrap(staging, id + ".parts") }

	// ---------------------------------------------------------------- zips

	function Retry(w: Sharing, id: string): (r: Sharing)
		ensures Valid(w) ==> Valid(r)
	{
		Change(w, id, (item: Item) => if item.IsBroken() then WithBuild(item, Preparing) else item)
	}

	// Whether the thread that makes this zip should go on.
	predicate WantsZip(w: Sharing, id: string) {
		var item := ItemOf(w, id);
		w.building.Some? && w.building.value.id == id && item.Some? && item.value.IsPreparing()
	}

	// The folder was listed again just before the zip is made: it can have changed since it was added.
	function ZipListed(w: Sharing, id: string, files: nat, bytes: nat): (r: Sharing)
		ensures Valid(w) ==> Valid(r)
	{
		ZipProgress(
			Change(w, id, (item: Item) => if item.kind.FolderZip? then item.(kind := item.kind.(files := files, bytes := bytes)) else item),
			id, 0, files)
	}

	function ZipProgress(w: Sharing, id: string, done: nat, total: nat): (r: Sharing)
		ensures Valid(w) ==> Valid(r)
	{
		if w.building.Some? && w.building.value.id == id then w.(building := Some(Building(id, done, total))) else w
	}

	function ZipEnded(w: Sharing, id: string, build: Build, autoSave: bool): (r: Sharing)
		ensures Valid(w) ==> Valid(r)
		ensures w.building.Some? && w.building.value.id == id ==> r.building.None?
	{
		if w.building.Some? && w.building.value.id == id then
			Change(w.(building := None), id, (item: Item) => AfterBuild(item, build, autoSave))
		else w
	}

	function AfterBuild(item: Item, build: Build, autoSave: bool): (r: Item)
		ensures SameThing(r, item)
	{
		if !item.IsPreparing() then item
		else
			var made := WithBuild(item, build);
			if made.IsReady() then Arrived(made, autoSave) else made
	}

	// ---------------------------------------------------------------- saves

	// `again`: it was saved, but that file is gone, or not in the save folder of today.
	predicate CanQueue(item: Item, again: bool) {
		item.IsReady() && !item.save.Queued? && !item.save.Saving? && (item.save.Saved? ==> again)
	}

	function QueueSave(w: Sharing, id: string, again: bool): (r: Sharing)
		ensures Valid(w) ==> Valid(r)
	{
		Change(w, id, (item: Item) => if CanQueue(item, again) then WithSave(item, Queued) else item)
	}

	predicate IsWaiting(item: Item) { item.save.Waiting? || (item.save.Cancelled? && item.save.isWaiting) }

	function QueueWaiting(w: Sharing): (r: Sharing)
		ensures Valid(w) ==> Valid(r)
	{
		ChangeAll(w, (item: Item) => if IsWaiting(item) then WithSave(item, Queued) else item)
	}

	// Auto-save was switched off: what did not start yet waits. What is being copied goes on.
	function SwitchOff(w: Sharing): (r: Sharing)
		ensures Valid(w) ==> Valid(r)
	{
		ChangeAll(w, (item: Item) => if item.save.Queued? then WithSave(item, Cancelled(true, 0)) else item)
	}

	function Cancel(w: Sharing, id: string): (r: Sharing)
		ensures Valid(w) ==> Valid(r)
	{
		Change(w, id, (item: Item) =>
			match item.save
			case Queued => WithSave(item, Cancelled(false, 0))
			case Saving(done, total, _) => WithSave(item, Saving(done, total, true))
			case _ => item)
	}

	// Whether the thread that copies this item should go on. It does when the session has ended: what was begun is finished.
	predicate WantsSave(w: Sharing, id: string) {
		var item := ItemOf(w, id);
		item.Some? && item.value.save.Saving? ==> !item.value.save.isCancelled
	}

	function SaveProgress(w: Sharing, id: string, done: nat, total: nat): (r: Sharing)
		ensures Valid(w) ==> Valid(r)
	{
		Change(w, id, (item: Item) =>
			if item.save.Saving? then WithSave(item, Saving(done, total, item.save.isCancelled)) else item)
	}

	// So many bytes are copied, of as many as before.
	function SaveAt(w: Sharing, id: string, done: nat): (r: Sharing)
		ensures Valid(w) ==> Valid(r)
	{
		Change(w, id, (item: Item) => if item.save.Saving? then WithSave(item, item.save.(done := done)) else item)
	}

	// A thread is done with its copy, one way or another. It gives back its place.
	function SaveEnded(w: Sharing, id: string, end: Save): (r: Sharing)
		requires end.Saved? || end.SaveFailed? || end.Cancelled?
		ensures Valid(w) ==> Valid(r)
	{
		Change(w.(saving := if w.saving == 0 then 0 else w.saving - 1), id,
			(item: Item) => if item.save.Saving? then WithSave(item, end) else item)
	}

	// ---------------------------------------------------------------- giving out work

	// Starts what can start: one zip, and so many copies that there are at most MostSaves. Called after each step.
	function Dispatch(w: Sharing): (r: (Sharing, seq<Work>))
		ensures Valid(w) ==> Valid(r.0)
		ensures r.0.building.Some? || w.building == r.0.building
		ensures |r.1| <= 1 + MostSaves
	{
		var (afterZip, zips) := DispatchZip(w);
		var (afterSaves, saves) := DispatchSaves(afterZip);
		(afterSaves, zips + saves)
	}

	function DispatchZip(w: Sharing): (r: (Sharing, seq<Work>))
		ensures Valid(w) ==> Valid(r.0)
		ensures r.0.saving == w.saving
		ensures w.building.Some? ==> r == (w, [])
		ensures |r.1| <= 1
		ensures r.1 != [] ==> w.building.None? && r.0.building.Some?
		ensures r.1 == [] ==> r.0 == w
	{
		if w.session.None? || w.building.Some? then (w, [])
		else
			var s := w.session.value;
			match Find(s.items, (item: Item) => item.IsPreparing())
			case None => (w, [])
			case Some(i) =>
				var item := s.items[i];
				(w.(building := Some(Building(item.id, 0, item.kind.files))), [MakeZip(item.id, s.staging, item.kind.folder)])
	}

	function DispatchSaves(w: Sharing): (r: (Sharing, seq<Work>))
		ensures Valid(w) ==> Valid(r.0)
		ensures r.0.building == w.building
		ensures |r.1| <= MostSaves - w.saving || r.1 == []
		ensures r.0.saving == w.saving + |r.1|
		decreases MostSaves - w.saving
	{
		if w.session.None? || w.saving >= MostSaves then (w, [])
		else
			match Find(w.session.value.items, (item: Item) => item.save.Queued? && item.IsReady())
			case None => (w, [])
			case Some(i) =>
				var item := w.session.value.items[i];
				var taken := Change(w, item.id, (it: Item) => WithSave(it, Saving(0, 0, false))).(saving := w.saving + 1);
				var (rest, more) := DispatchSaves(taken);
				(rest, [CopyOut(item.id, item.source, item.name)] + more)
	}
}
