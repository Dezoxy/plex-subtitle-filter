operator = person "Library operator" "Configures the patch and verifies the resulting subtitle inventory."
plex = softwareSystem "Plex Media Server" "Analyzes library files, stores their inventories and serves media." "External"

operator -> filter "Configures the filter and checks a test item" "Environment variables and CLI" "Person"
operator -> plex "Requests analysis and retrieves the item inventory" "HTTP" "Person"
plex -> filter "Invokes the patched scanner to analyze media" "Scanner command line"
