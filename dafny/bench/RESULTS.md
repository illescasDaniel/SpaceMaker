# Results

Each block: what was measured, when, and on which code. `run.py` makes the table. `~` marks noisy figures.

## 2027-01-02, first port (before the performance review), on dafny-plus 0.4.1

4 cores, busy machine (load 1 to 8), 512 MiB big file. Large ratios held over several runs; differences under 1.3x are noise.

| Measured | Python | Dafny |
|---|---:|---:|
| Start to first answer (ms) | 580 | ~27 |
| Memory idle; after the run; highest peak (MB) | 70; 133; 155 | 32; 139; 143 |
| Settings, empty: p50 (ms); requests/s at 8 connections | 6.0; 40 | 0.22; 22,481 |
| Settings, 100 items | 9.7; 21 | 0.87; 3,694 |
| Settings, 1000 items | 42; ~5 | 5.1; ~298 |
| Settings, library of 5000 files | 198; 2.1 | 1.6; ~962 |
| Wi-Fi 200 x 50 KB, 4 connections (files/s) | 31 | ~1,832 |
| Wi-Fi, all in one request: 200; 500; 1000 files (s) | 6.5; 27; 82 | 0.06; 0.14; 0.29 |
| Wi-Fi big file (MB/s) | 190 | 450 |
| Phone transfer, big file (MB/s) | 197 | 423 |
| PC adds 300 files (ms) | 81 | ~15 |
| Zip of 2000 x 20 KB (s) | ~0.21 | 0.44 |
| Zip of one big file (s) | 0.45 | 0.31 |
| Download of a big file; 8 at once (MB/s) | 211; 221 | ~881; ~1,558 |
| Download all, 200 x 1 MB (s) | 0.93 | 0.54 |
| Save a big item (s) | 0.21 | 0.20 |
| Unlock, scrypt (ms) | ~58 | ~86 |

With the zip writer of dafny-plus instead of the port's own, the zip of 2000 files takes ~0.10 s.
