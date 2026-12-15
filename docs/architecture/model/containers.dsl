!element filter {
    launcher = container "Launcher" "Checks the bundle and Plex build, installs the scanner wrapper and starts Plex." "POSIX shell"
    scanner = container "Scanner integration" "Runs the original scanner with an in-process filter during analysis." "POSIX shell, C, FFmpeg"
    checker = container "Inventory checker" "Validates stream indices and external SRT in a Plex item inventory." "Python CLI"
}

operator -> filter.launcher "Supplies a trusted bundle digest and library path pairs" "Environment variables" "Person"
operator -> filter.checker "Passes the Plex metadata for a test item" "XML on standard input" "Person"
filter.launcher -> filter.scanner "Installs the scanner wrapper" "Linux filesystem"
filter.launcher -> plex "Starts the Plex image entrypoint" "Process exec"
plex -> filter.scanner "Invokes scanner analysis" "Scanner command line"
