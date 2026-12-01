// Plasma marks the update script per user. The skeleton marker additionally
// protects established KDE profiles that encounter this script for the first time.
(function () {
    var markerPath = userDataPath() + "/.config/windows12-desktoprc";
    if (!fileExists(markerPath)) {
        return;
    }
    var marker = ConfigFile(markerPath, "Windows12InitialLayout");
    if (marker.readEntry("State") !== "pending") {
        return;
    }
    marker.writeEntry("State", "consumed");

    var allPanels = panels();
    var panel = allPanels.length ? allPanels[0] : new Panel;
    panel.location = "bottom";
    panel.height = 48;
    var widgets = panel.widgets();
    var launcher = null;
    var tasks = null;
    var present = {};
    for (var i = 0; i < widgets.length; ++i) {
        present[widgets[i].type] = true;
        if (widgets[i].type === "org.kde.plasma.kickoff") launcher = widgets[i];
        if (widgets[i].type === "org.kde.plasma.icontasks") tasks = widgets[i];
    }
    if (!launcher) launcher = panel.addWidget("org.kde.plasma.kickoff");
    launcher.currentConfigGroup = ["General"];
    launcher.writeConfig("icon", "start-here-kde");
    if (!tasks) tasks = panel.addWidget("org.kde.plasma.icontasks");
    // addWidget appends: a repaired partial panel still needs a left-hand menu.
    // Keep all existing widgets while placing these fresh-profile essentials first.
    launcher.index = 0;
    tasks.index = 1;
    tasks.currentConfigGroup = ["General"];
    var browser = applicationExists("chromium.desktop") ? "chromium.desktop" : "firefox-esr.desktop";
    tasks.writeConfig("launchers", [
        "applications:org.kde.dolphin.desktop",
        "applications:" + browser,
        "applications:libreoffice-startcenter.desktop",
        "applications:org.kde.discover.desktop",
        "applications:windows12-welcome.desktop"
    ]);
    // Repair each missing essential widget even on a partially populated panel.
    if (!present["org.kde.plasma.systemtray"]) panel.addWidget("org.kde.plasma.systemtray");
    if (!present["org.kde.plasma.digitalclock"]) panel.addWidget("org.kde.plasma.digitalclock");
    if (!present["org.kde.plasma.showdesktop"]) panel.addWidget("org.kde.plasma.showdesktop");
    var screens = desktops();
    for (var j = 0; j < screens.length; ++j) {
        screens[j].wallpaperPlugin = "org.kde.image";
        screens[j].currentConfigGroup = ["Wallpaper", "org.kde.image", "General"];
        screens[j].writeConfig("Image", "file:///usr/share/wallpapers/Windows12/contents/images/3840x2160.svg");
    }
}());
