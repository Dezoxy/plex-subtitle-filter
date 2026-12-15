systemContext filter "SystemContext" "Who uses the patch, and where does Plex fit?" {
    title "Plex subtitle filter | System context"
    include operator filter plex
    autoLayout lr
}

container filter "Containers" "Where does filtering run, and how is the result checked?" {
    title "Plex subtitle filter | Applications"
    include operator plex filter.launcher filter.scanner filter.checker
    autoLayout lr
}
