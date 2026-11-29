# Security

forza-xds-tool reads and writes Forza Horizon 1 `.xds` textures and `.xdc` profile thumbnails. It runs locally, makes no network requests and needs no special permissions.

## Limits you should know

- It parses files with its own parsers. A damaged or hostile file can make a command fail or use a lot of memory, so open files from sources you trust.
- Commands that write take an explicit output path and refuse to write when an input check fails, but always keep a backup of any game file you replace.

## Reporting

Please report problems with GitHub's private vulnerability reporting ("Security" tab, "Report a vulnerability") instead of a public issue.
