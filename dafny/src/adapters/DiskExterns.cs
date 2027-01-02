// The C# side of Disk.dfy. Nothing here decides anything, and no exception leaves it.
#nullable enable
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using BigInteger = System.Numerics.BigInteger;
using Text = Dafny.ISequence<Dafny.Rune>;

namespace Adapters.Disk {
	public partial class Copying {
		private const int BufferSize = 1 << 20;
		internal FileStream? source;
		internal Stream? target;
		internal string? created;   // the new file, or null for an entry of a zip
		private byte[]? buffer;

		public BigInteger Size() {
			try { return source!.Length; } catch (Exception) { return -1; }
		}

		public void Step(int most, out int copied, out int number, out Text message) {
			copied = 0;
			try {
				buffer ??= new byte[Math.Min(most, BufferSize)];
				copied = source!.Read(buffer, 0, Math.Min(most, buffer.Length));
				target!.Write(buffer, 0, copied);
				number = DiskExterns.Fine(out message);
			} catch (Exception e) { number = DiskExterns.Number(e, out message); }
		}

		public void Close(bool keep, out int number, out Text message) {
			number = DiskExterns.Fine(out message);
			try { source?.Dispose(); } catch (Exception) { }
			try { target?.Dispose(); } catch (Exception e) { number = DiskExterns.Number(e, out message); }
			if (created != null && (!keep || number != 0)) { try { File.Delete(created); } catch (Exception) { } }
		}
	}

	public partial class Zip {
		internal string path = "";
		internal ZipArchive? archive;

		public void Add(Text source, Text name, out Copying copying, out int number, out Text message) {
			copying = new Copying();
			try {
				var file = DiskExterns.OpenSource(Plus.Interop.ToNet(source));
				copying.source = file;
				var entry = archive!.CreateEntry(Plus.Interop.ToNet(name), CompressionLevel.NoCompression);
				var changed = File.GetLastWriteTime(file.SafeFileHandle);
				// What the format can say.
				if (changed.Year is >= 1980 and <= 2107) { entry.LastWriteTime = changed; }
				copying.target = entry.Open();
				number = DiskExterns.Fine(out message);
			} catch (Exception e) {
				copying.source?.Dispose();
				number = DiskExterns.Number(e, out message);
			}
		}

		public void Close(bool keep, out int number, out Text message) {
			number = DiskExterns.Fine(out message);
			try { archive?.Dispose(); } catch (Exception e) { number = DiskExterns.Number(e, out message); }
			if (!keep || number != 0) { try { File.Delete(path); } catch (Exception) { } }
		}
	}
}

namespace Adapters {
	public static class DiskExterns {
		private const int DiskIsFull = 28, QuotaIsReached = 122;   // ENOSPC and EDQUOT on Linux
		private const int WindowsDiskIsFull = unchecked((int)0x80070070);

		internal static int Fine(out Text message) { message = Dafny.Sequence<Dafny.Rune>.Empty; return 0; }

		internal static int Number(Exception e, out Text message) {
			message = Plus.Interop.ToDafny(e.Message);
			return e switch {
				FileNotFoundException or DirectoryNotFoundException => 1,
				IOException io when io.HResult is DiskIsFull or QuotaIsReached or WindowsDiskIsFull => 4,
				IOException io when io.HResult is 17 or unchecked((int)0x80070050) => 2,   // EEXIST
				UnauthorizedAccessException => 3,
				_ => 5,
			};
		}

		internal static FileStream OpenSource(string path) =>
			new(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete, 0, FileOptions.SequentialScan);

		public static void StartCopy(Text source, Text to, out Disk.Copying copying, out int number, out Text message) {
			copying = new Disk.Copying();
			try {
				copying.source = OpenSource(Plus.Interop.ToNet(source));
				string path = Plus.Interop.ToNet(to);
				copying.target = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.Read, 0);
				copying.created = path;
				number = Fine(out message);
			} catch (Exception e) {
				copying.source?.Dispose();
				number = Number(e, out message);
			}
		}

		public static void CreateZip(Text path, out Disk.Zip zip, out int number, out Text message) {
			zip = new Disk.Zip();
			try {
				zip.path = Plus.Interop.ToNet(path);
				zip.archive = new ZipArchive(new FileStream(zip.path, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None, 1 << 16), ZipArchiveMode.Create);
				number = Fine(out message);
			} catch (Exception e) { number = Number(e, out message); }
		}

		public static void MoveNew(Text source, Text to, out int number, out Text message) {
			try {
				File.Move(Plus.Interop.ToNet(source), Plus.Interop.ToNet(to), false);
				number = Fine(out message);
			} catch (Exception e) {
				number = Number(e, out message);
				// .NET has one exception for "is there already" and much else.
				if (number == 5 && File.Exists(Plus.Interop.ToNet(to)) && File.Exists(Plus.Interop.ToNet(source))) { number = 2; }
			}
		}

		public static BigInteger SizeOf(Text path) {
			try {
				using var file = File.OpenHandle(Plus.Interop.ToNet(path), FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
				return RandomAccess.GetLength(file);
			} catch (Exception) { return -1; }
		}

		public static BigInteger FreeSpace(Text path) {
			try { return new DriveInfo(Plus.Interop.ToNet(path)).AvailableFreeSpace; } catch (Exception) { return -1; }
		}

		private static readonly EnumerationOptions Everything = new() { AttributesToSkip = 0, IgnoreInaccessible = true, RecurseSubdirectories = false };

		private static bool IsLink(FileSystemInfo entry) => (entry.Attributes & FileAttributes.ReparsePoint) != 0;

		public static void FilesBelow(Text folder, out Dafny.ISequence<Text> names, out BigInteger bytes) {
			var found = new List<Text>();
			long size = 0;
			// Depth first with a stack of our own; `prefix` is where the folder is, seen from the first one.
			var pending = new Stack<(DirectoryInfo Folder, string Prefix)>();
			pending.Push((new DirectoryInfo(Plus.Interop.ToNet(folder)), ""));
			while (pending.Count > 0) {
				var (current, prefix) = pending.Pop();
				FileSystemInfo[] entries;
				try { entries = current.GetFileSystemInfos("*", Everything); } catch (Exception) { continue; }
				Array.Sort(entries, (a, b) => string.CompareOrdinal(a.Name, b.Name));
				foreach (var entry in entries) {
					try {
						if (entry is not FileInfo file || IsLink(file) || Plus.SystemInterop.IsOther(file.FullName)) { continue; }
						size += file.Length;
						found.Add(Plus.Interop.ToDafny(prefix + file.Name));
					} catch (Exception) { }   // gone while we look
				}
				for (int i = entries.Length - 1; i >= 0; i--) {
					if (entries[i] is DirectoryInfo inner && !IsLink(inner)) { pending.Push((inner, prefix + inner.Name + "/")); }
				}
			}
			names = Dafny.Sequence<Text>.FromArray(found.ToArray());
			bytes = size;
		}

		public static void CountBelow(Text folder, Dafny.ISequence<Text> extensions, Dafny.ISequence<Text> skipped, out BigInteger all, out BigInteger some) {
			var wanted = new HashSet<string>(extensions.Select(e => "." + Plus.Interop.ToNet(e)), StringComparer.OrdinalIgnoreCase);
			var closed = new HashSet<string>(skipped.Select(Plus.Interop.ToNet));
			long files = 0, matching = 0;
			var pending = new Stack<string>();
			pending.Push(Plus.Interop.ToNet(folder));
			while (pending.Count > 0) {
				try {
					var entries = new System.IO.Enumeration.FileSystemEnumerable<(string? Folder, bool Matches)>(pending.Pop(),
						(ref System.IO.Enumeration.FileSystemEntry entry) => entry.IsDirectory
							? (entry.ToFullPath(), false)
							: (null, wanted.Count > 0 && wanted.Contains(Path.GetExtension(entry.FileName).ToString())), Everything);
					foreach (var (inner, matches) in entries) {
						if (inner == null) { files++; if (matches) { matching++; } }
						else if (!closed.Contains(Path.GetFileName(inner)) && new DirectoryInfo(inner).LinkTarget == null) { pending.Push(inner); }
					}
				} catch (Exception) { }   // no such folder, or not for us
			}
			all = files;
			some = matching;
		}

		[DllImport("libc", EntryPoint = "access", SetLastError = true)]
		private static extern int Access([MarshalAs(UnmanagedType.LPUTF8Str)] string path, int mode);

		public static bool CanWriteTo(Text folder) {
			try {
				string path = Plus.Interop.ToNet(folder);
				return Directory.Exists(path) && (OperatingSystem.IsWindows() || Access(path, 2 | 1) == 0);   // W_OK | X_OK
			} catch (Exception) { return false; }
		}

		[DllImport("libc", EntryPoint = "realpath", SetLastError = true)]
		private static extern IntPtr Realpath([MarshalAs(UnmanagedType.LPUTF8Str)] string path, IntPtr buffer);

		[DllImport("libc", EntryPoint = "free")]
		private static extern void Free(IntPtr memory);

		public static Text RealPath(Text path) {
			string text = Plus.Interop.ToNet(path);
			try {
				if (OperatingSystem.IsWindows()) { return Plus.Interop.ToDafny(Path.GetFullPath(text)); }
				string rest = "";
				for (string there = text; ; there = Path.GetDirectoryName(there) ?? "/") {
					var found = Realpath(there, IntPtr.Zero);
					if (found != IntPtr.Zero) {
						string real = Marshal.PtrToStringUTF8(found) ?? there;
						Free(found);
						return Plus.Interop.ToDafny(rest.Length == 0 ? real : Path.GetFullPath(Path.Join(real, rest)));
					}
					if (there is "/" or "") { return Plus.Interop.ToDafny(Path.GetFullPath(text)); }
					rest = Path.Join(Path.GetFileName(there), rest);
				}
			} catch (Exception) { return path; }
		}

		public static Text LanAddress() {
			try {
				// Nothing is sent: the system only says which address it would use.
				using var socket = new Socket(AddressFamily.InterNetwork, SocketType.Dgram, ProtocolType.Udp);
				socket.Connect(new IPAddress(new byte[] { 8, 8, 8, 8 }), 80);
				if (socket.LocalEndPoint is IPEndPoint end && !IPAddress.IsLoopback(end.Address)) { return Plus.Interop.ToDafny(end.Address.ToString()); }
			} catch (Exception) { }
			try {
				foreach (var address in Dns.GetHostAddresses(Dns.GetHostName(), AddressFamily.InterNetwork)) {
					string text = address.ToString();
					if (!IPAddress.IsLoopback(address) && !text.StartsWith("169.254.")) { return Plus.Interop.ToDafny(text); }
				}
			} catch (Exception) { }
			return Plus.Interop.ToDafny("127.0.0.1");
		}

		public static void LocalTime(out int hour, out int minute) { var now = DateTime.Now; hour = now.Hour; minute = now.Minute; }
	}
}
