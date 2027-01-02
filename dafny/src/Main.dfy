// SpaceMaker: photos and files of a phone, over Wi-Fi or USB, without a cloud.
//   --host ADDRESS     default 0.0.0.0, so that phones get in; 127.0.0.1 for this machine only
//   --port NUMBER      default 8765
//   --static FOLDER    the pages
//   --legal FOLDER     the legal documents
module SpaceMaker {
	import opened Std.Wrappers
	import Plus.Console
	import Plus.Env
	import Plus.Format
	import Plus.Http.Middleware
	import Plus.Http.Server
	import Plus.Http.WebSocket
	import Plus.Log
	import Plus.Parse
	import Plus.Shared
	import Adapters.Host
	import Adapters.Store
	import Application.Engine
	import Application.State
	import Application.Transfers
	import Domain.LanPolicy
	import Domain.Passcode
	import Web.Api
	import Web.Guard
	import Web.Pages
	import Web.Snapshot
	import Web.Streams

	datatype Options = Options(host: string, port: nat, pages: string, legal: string)

	const Usual := Options("0.0.0.0", 8765, "src/spacemaker/adapters/inbound/web/static", "docs/legal")

	function Read(arguments: seq<string>, options: Options): Result<Options, string>
		decreases |arguments|
	{
		if |arguments| == 0 then Success(options)
		else if |arguments| == 1 then Failure("usage: spacemaker [--host ADDRESS] [--port NUMBER] [--static FOLDER] [--legal FOLDER]")
		else
			var (name, value, rest) := (arguments[0], arguments[1], arguments[2..]);
			match name
			case "--host" => Read(rest, options.(host := value))
			case "--port" =>
				(match Parse.Nat(value)
				case Success(port) => if 1 <= port <= 65535 then Read(rest, options.(port := port)) else Failure("--port is from 1 to 65535")
				case Failure(_) => Failure("--port is a number"))
			case "--static" => Read(rest, options.(pages := value))
			case "--legal" => Read(rest, options.(legal := value))
			case _ => Failure("unknown option " + name)
	}

	const MostBodyBytes := 4 * 1024 * 1024
	const BodyMilliseconds := 30_000
	const MostRequests := 1000
	const Threads := 128

	method Main()
		decreases *
	{
		var arguments := Env.Args();
		var options := Read(arguments, Usual);
		if options.Failure? { Stop(options.error); return; }
		var failure := Serve(options.value);
		Stop(failure);
	}

	method Stop(why: string) {
		var _ := Console.WriteErrorLine("spacemaker: " + why);
		Env.Exit(1);
	}

	// Returns only when it cannot go on.
	method Serve(options: Options) returns (failure: string)
		decreases *
	{
		var places := Host.Find();
		if places.Failure? { return places.error; }
		var pages := Pages.Load(options.pages, options.legal);
		if pages.Failure? { return pages.error; }
		var engine := Start(places.value, options.port, pages.value.version);
		var isOpen := !LanPolicy.IsThisMachine(options.host);
		var uploads := new Streams.PhotoUploads(engine);
		var sends := new Streams.TransferUploads(engine);
		var downloads := new Streams.Downloads(engine);
		var news := new Streams.News(engine);
		var routes := new Api.Handler(engine, pages.value, options.port, isOpen);
		var gate := new Guard.Gate(engine, pages.value, options.port);
		var handler := new Middleware.Gated(gate, routes);
		var live := Middleware.AllBehind(gate, Streams.All(uploads, sends, downloads, news));
		var config := Server.Config(options.host, options.port, Server.Plain, MostBodyBytes, BodyMilliseconds, MostRequests, Threads);
		var ended := Server.ServeHandler(config, handler, live);
		Transfers.Leave(engine);
		return Why(ended, options);
	}

	function Why(error: Server.Error, options: Options): string {
		match error
		case AddressInUse => "another program uses port " + Format.Nat(options.port)
		case PermissionDenied => "this user may not listen on port " + Format.Nat(options.port)
		case InvalidAddress => "there is no address " + options.host + " here"
		case Stopped => "stopped"
		case Other(message) => message
		case _ => "the server cannot go on"
	}

	method Start(places: Host.Places, port: nat, version: string) returns (engine: Engine.Engine) {
		var preferences := Store.ReadPreferences(places.data);
		var lock, wasDamaged := Store.ReadLock(places.data);
		var first := State.Initial(places.defaultLibrary, preferences, State.Security(lock, wasDamaged, Passcode.Attempts([])));
		var cell := Shared.Create<State.App>((app: State.App) => app.Valid(), first);
		var writing := Shared.NewLock();
		var moving := Shared.NewLock();
		var rooms := WebSocket.NewRooms();
		var painter := new Snapshot.Painter(places, port, version);
		engine := new Engine.Engine(cell, writing, moving, rooms, places, painter, Log.Log());
	}
}
