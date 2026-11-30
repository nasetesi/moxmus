sub init()
    ApplyFont(m.top.FindNode("busyLabel"), UiBodyFont())
    ApplyFont(m.top.FindNode("bootLabel"), UiBodyFont())
    ApplyFont(m.top.FindNode("toast"), UiBodyFont())
    m.screens = m.top.FindNode("screens")
    m.busyScrim = m.top.FindNode("busyScrim")
    m.busyLabel = m.top.FindNode("busyLabel")
    m.toast = m.top.FindNode("toast")
    m.bootOverlay = m.top.FindNode("bootOverlay")
    m.bootLabel = m.top.FindNode("bootLabel")
    m.bootFade = m.top.FindNode("bootFade")
    m.bootClock = CreateObject("roTimespan")
    if m.bootFade <> invalid then m.bootFade.observeField("state", "onBootFadeState")
    ' Say something only once the wait is long enough to need explaining; a fast boot
    ' should look like one uninterrupted splash.
    m.bootSlow = createObject("roSGNode", "Timer")
    m.bootSlow.duration = 2.5
    m.bootSlow.repeat = false
    m.bootSlow.observeField("fire", "onBootSlow")
    ' Last resort. The overlay is driven by HomeScreen.ready, and a channel stuck on
    ' its own logo is the worst failure there is - so it comes down regardless.
    m.bootGuard = createObject("roSGNode", "Timer")
    m.bootGuard.duration = 15
    m.bootGuard.repeat = false
    m.bootGuard.observeField("fire", "onBootGuard")
    m.stack = []
    m.httpSeq = 0
    m.httpTasks = []
    m.booted = false
    m.pendingLink = invalid
    m.deepLinkBusy = false
    m.toastTimer = createObject("roSGNode", "Timer")
    m.toastTimer.duration = 3.2
    m.toastTimer.repeat = false
    m.toastTimer.observeField("fire", "onToastFire")
    ' Fallback if main.brs cannot set boot after Show(). A Timer started here
    ' typically only fires once the scene is shown, unlike work in init().
    m.bootTimer = createObject("roSGNode", "Timer")
    m.bootTimer.duration = 0.05
    m.bootTimer.repeat = false
    m.bootTimer.observeField("fire", "startApp")
    m.bootTimer.control = "start"
    ApplySceneBackground(m.top)
end sub

sub onBootField()
    startApp()
end sub

sub startApp()
    if m.booted then return
    m.booted = true
    if m.bootTimer <> invalid then m.bootTimer.control = "stop"
    if m.bootLabel <> invalid then m.bootLabel.text = "Connecting..."

    caps = DetectCaps()
    m.global.caps = caps
    m.global.capsQuery = CapsQueryFrom(caps)

    ' Empty registry means first run: show the server URL screen.
    ' Do not treat the default URL as already configured.
    server = RegGet("server_url", "")
    session = RegGet("session", "")
    username = RegGet("username", "")
    m.global.serverUrl = server
    m.global.session = session
    m.global.username = username

    if not IsNonEmpty(server)
        hideBoot()
        showScreen("setup", { url: DefaultServer() })
    else if not IsNonEmpty(session)
        hideBoot()
        showScreen("login", { server: server })
    else
        ' Do NOT hide the logo here. The home screen is built behind it and raises
        ' `ready` when its rows, hero and focus are in place; only then does the
        ' overlay fade. Previously this hid the splash instantly and the empty home
        ' screen put its own full-screen "Loading your home..." scrim up - a second
        ' screen, with the logo at a third size.
        m.bootSlow.control = "start"
        m.bootGuard.control = "start"
        showScreen("home", {})
        hm = currentScreenNode()
        if hm <> invalid and hm.HasField("ready") then hm.observeField("ready", "onHomeReady")
        apiGet("/api/me", "me")
        tryDeepLink()
    end if
end sub

function currentScreenNode() as Object
    n = m.screens.GetChildCount()
    if n = 0 then return invalid
    return m.screens.GetChild(n - 1)
end function

sub onHomeReady()
    finishBoot("home ready")
end sub

sub onBootSlow()
    if m.bootOverlay <> invalid and m.bootOverlay.visible and m.bootLabel <> invalid
        m.bootLabel.text = "Loading your home..."
    end if
end sub

sub onBootGuard()
    finishBoot("guard timeout")
end sub

' Fade the splash out once, leaving the home screen already drawn underneath.
sub finishBoot(why = "" as String)
    if m.bootClock <> invalid
        FocusLog("boot: revealing home after " + AsStr(m.bootClock.TotalMilliseconds()) + "ms (" + why + ")")
    end if
    if m.bootSlow <> invalid then m.bootSlow.control = "stop"
    if m.bootGuard <> invalid then m.bootGuard.control = "stop"
    if m.bootOverlay = invalid or not m.bootOverlay.visible then return
    if m.bootFade = invalid
        hideBoot()
        return
    end if
    m.bootFade.control = "start"
end sub

sub onBootFadeState()
    if m.bootFade = invalid then return
    if AsStr(m.bootFade.state) = "stopped"
        hideBoot()
        m.bootOverlay.opacity = 1.0
    end if
end sub

sub onInputArgs()
    info = m.top.inputArgs
    if info = invalid then return
    cid = AsStr(info.contentId)
    if cid = "" then return
    m.pendingLink = { contentId: cid, mediaType: AsStr(info.mediaType) }
    tryDeepLink()
end sub

sub tryDeepLink()
    if m.pendingLink = invalid then return
    if not IsNonEmpty(m.global.session) then return
    if not IsNonEmpty(m.global.serverUrl) then return
    if m.deepLinkBusy = true then return
    cid = AsStr(m.pendingLink.contentId).Trim()
    if cid = ""
        m.pendingLink = invalid
        return
    end if
    m.deepLinkBusy = true
    mt = LCase(AsStr(m.pendingLink.mediaType))
    if IsDigits(cid)
        apiGet("/api/items/" + cid, "deeplink")
        return
    end if
    if mt = "series" or mt = "season" or mt = "tvshow" or mt = "tv"
        apiGet("/api/search?q=" + UrlEncode(cid), "deeplink-search")
        return
    end if
    apiGet("/api/search?q=" + UrlEncode(cid), "deeplink-search")
end sub

function IsDigits(s as String) as Boolean
    if s = invalid or s = "" then return false
    i = 1
    while i <= s.Len()
        ch = Mid(s, i, 1)
        if ch < "0" or ch > "9" then return false
        i = i + 1
    end while
    return true
end function

sub openDeepLinkItem(it as Object)
    if it = invalid then return
    mt = ""
    if m.pendingLink <> invalid then mt = LCase(AsStr(m.pendingLink.mediaType))
    kind = AsStr(it.kind)
    showName = FirstNonEmpty(it.show, it.show_title, "")
    libId = AsInt(it.library_id)
    if mt = "series" or mt = "season" or mt = "tvshow" or mt = "tv" or kind = "show"
        if showName = "" then showName = FirstNonEmpty(it.title, "")
        if IsNonEmpty(showName) and libId > 0
            ensureHomeUnder()
            openShow(libId, showName)
            return
        end if
    end if
    if kind = "episode" and mt = "series" and IsNonEmpty(showName) and libId > 0
        ensureHomeUnder()
        openShow(libId, showName)
        return
    end if
    ensureHomeUnder()
    openDetails(it)
end sub

sub ensureHomeUnder()
    if m.stack.Count() = 0
        openHome()
        return
    end if
    name = m.stack[m.stack.Count() - 1].name
    if name = "login" or name = "setup"
        openHome()
    end if
end sub

sub hideBoot()
    if m.bootOverlay <> invalid then m.bootOverlay.visible = false
end sub

sub showErrorDialog(title as String, message as String)
    d = CreateObject("roSGNode", "Dialog")
    d.title = title
    d.message = message
    d.buttons = ["OK"]
    d.observeField("buttonSelected", "onErrorDialogButton")
    m.errDialog = d
    m.top.dialog = d
end sub

sub onErrorDialogButton()
    m.top.dialog = invalid
    m.errDialog = invalid
end sub

sub showBusy(text = "" as String)
    ' While the boot splash is up it IS the loading state; a second full-screen scrim
    ' over it is the "second screen" this flow exists to avoid.
    if m.bootOverlay <> invalid and m.bootOverlay.visible = true then return
    m.busyLabel.text = text
    m.busyScrim.visible = true
end sub

sub hideBusy()
    m.busyScrim.visible = false
end sub

sub showToast(text as String)
    m.toast.text = text
    m.toast.visible = true
    m.toastTimer.control = "stop"
    m.toastTimer.control = "start"
end sub

sub onToastFire()
    m.toast.visible = false
end sub

sub clearSession()
    m.global.session = ""
    m.global.username = ""
    RegClear("session")
    RegClear("username")
end sub

sub saveServer(url as String)
    u = url.Trim()
    while u.Right(1) = "/"
        u = u.Left(u.Len() - 1)
    end while
    m.global.serverUrl = u
    RegSet("server_url", u)
end sub

sub saveSession(token as String, username = "" as String)
    m.global.session = token
    if username <> "" then m.global.username = username
    RegSet("session", token)
    if username <> "" then RegSet("username", username)
end sub

sub showScreen(name as String, params as Object, replace = true as Boolean)
    if params = invalid then params = {}
    if replace
        n = m.screens.GetChildCount()
        if n > 0 then m.screens.RemoveChildrenIndex(n, 0)
        m.stack = []
    else
        ' hide current
        n = m.screens.GetChildCount()
        if n > 0 then m.screens.GetChild(n - 1).visible = false
    end if
    node = m.screens.CreateChild(screenComponent(name))
    if node = invalid
        showToast("Missing screen: " + name)
        showErrorDialog("Could not open " + name, "The " + name + " screen failed to load. Try installing the channel again.")
        return
    end if
    node.id = "screen-" + name + "-" + AsStr(m.screens.GetChildCount())
    if node.HasField("params") then node.params = params
    node.visible = true
    node.SetFocus(true)
    if node.HasField("shown") then node.shown = true
    m.stack.Push({ name: name, node: node })
end sub

function screenComponent(name as String) as String
    if name = "setup" then return "SetupScreen"
    if name = "login" then return "LoginScreen"
    if name = "home" then return "HomeScreen"
    if name = "library" then return "LibraryScreen"
    if name = "search" then return "SearchScreen"
    if name = "details" then return "DetailsScreen"
    if name = "player" then return "PlayerScreen"
    if name = "settings" then return "SettingsScreen"
    return "HomeScreen"
end function

sub goBack()
    if m.stack.Count() <= 1 then return
    top = m.stack.Pop()
    m.screens.RemoveChild(top.node)
    prev = m.stack[m.stack.Count() - 1]
    prev.node.visible = true
    prev.node.SetFocus(true)
    if prev.node.HasField("shown") then prev.node.shown = true
    if prev.node.HasField("resumed") then prev.node.resumed = true
end sub

sub openSetup()
    showScreen("setup", { url: m.global.serverUrl }, true)
end sub

sub openLogin()
    showScreen("login", { server: m.global.serverUrl }, true)
end sub

sub openHome()
    showScreen("home", {}, true)
end sub

sub openSearch()
    showScreen("search", {}, true)
end sub

sub openLibraries()
    showScreen("library", { listOnly: true }, true)
end sub

sub openLibrary(lib as Object)
    showScreen("library", { library: lib }, false)
end sub

sub openSettings()
    showScreen("settings", {}, true)
end sub

sub openDetails(item as Object)
    showScreen("details", { item: item }, false)
end sub

sub openShow(libId as Integer, showName as String)
    showScreen("details", { show: showName, libraryId: libId }, false)
end sub

sub openPlayer(item as Object, options = invalid as Object)
    if options = invalid then options = {}
    options.item = item
    showScreen("player", options, false)
end sub

sub apiGet(path as String, id as String, cbNode = invalid as Object)
    apiRequest("GET", path, invalid, id, cbNode)
end sub

sub apiPost(path as String, body as Object, id as String, cbNode = invalid as Object)
    apiRequest("POST", path, body, id, cbNode)
end sub

sub apiRequest(method as String, path as String, body as Object, id as String, cbNode = invalid as Object)
    url = path
    if path.Left(4) <> "http"
        url = JoinUrl(m.global.serverUrl, path)
    end if
    task = createObject("roSGNode", "HttpTask")
    ' keep the task alive
    m.httpTasks.Push(task)
    task.observeField("response", "onHttpResponse")
    req = {
        method: method,
        url: url,
        token: m.global.session,
        body: body,
        id: id
    }
    if cbNode <> invalid then req.cbTag = cbNode.id
    task.request = req
    task.control = "RUN"
    ' stash callback node id on the task via request only
    m.httpSeq = m.httpSeq + 1
end sub

sub onHttpResponse(event as Object)
    resp = event.GetData()
    ' drop finished tasks
    keep = []
    for each t in m.httpTasks
        if t <> invalid and t.response = invalid
            keep.Push(t)
        end if
    end for
    m.httpTasks = keep
    if resp = invalid then return
    dispatchHttp(resp)
end sub

sub onBusyText()
    t = m.top.busyText
    if t = invalid then return
    if t = "-" then hideBusy() else showBusy(t)
end sub

sub onToastText()
    t = m.top.toastText
    if IsNonEmpty(t) then showToast(t)
end sub

sub onApiCommand()
    c = m.top.apiCommand
    if c = invalid then return
    method = "GET"
    if c.method <> invalid then method = c.method
    body = invalid
    if c.body <> invalid then body = c.body
    id = ""
    if c.id <> invalid then id = c.id
    path = ""
    if c.path <> invalid then path = c.path
    if path = "" then return
    apiRequest(method, path, body, id, invalid)
end sub

sub onNavCommand()
    c = m.top.navCommand
    if c = invalid or c.action = invalid then return
    a = c.action
    if a = "setup" then
        openSetup()
    else if a = "login" then
        if c.server <> invalid then saveServer(c.server)
        openLogin()
    else if a = "home" then
        openHome()
        tryDeepLink()
    else if a = "search" then
        openSearch()
    else if a = "libraries" then
        openLibraries()
    else if a = "library" then
        openLibrary(c.library)
    else if a = "settings" then
        openSettings()
    else if a = "details" then
        openDetails(c.item)
    else if a = "show" then
        openShow(AsInt(c.libraryId), AsStr(c.show))
    else if a = "player" then
        openPlayer(c.item, c.options)
    else if a = "back" then
        goBack()
    else if a = "signout" then
        if IsNonEmpty(m.global.session)
            apiPost("/api/logout", {}, "logout")
        end if
        clearSession()
        openLogin()
    else if a = "saveserver" then
        saveServer(AsStr(c.url))
    else if a = "savesession" then
        saveSession(AsStr(c.token), AsStr(c.username))
        tryDeepLink()
    else if a = "clearsession" then
        clearSession()
    end if
end sub

sub dispatchHttp(resp as Object)
    id = resp.id
    if id = "me"
        if not resp.ok
            clearSession()
            openLogin()
            if resp.status <> 401 then showToast(FirstNonEmpty(resp.error, "Could not sign in"))
            return
        end if
        if type(resp.json) = "roAssociativeArray"
            if IsNonEmpty(resp.json.username) then saveSession(m.global.session, resp.json.username)
        end if
        tryDeepLink()
        return
    end if
    if id = "deeplink" or id = "deeplink-search"
        m.deepLinkBusy = false
        handleDeepLinkResponse(resp, id)
        return
    end if
    ' forward to the current screen if it handles responses
    if m.stack.Count() > 0
        node = m.stack[m.stack.Count() - 1].node
        if node <> invalid and node.HasField("httpResponse")
            node.httpResponse = resp
        end if
    end if
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if key = "back"
        if m.stack.Count() > 1
            topName = m.stack[m.stack.Count() - 1].name
            if topName = "player" or topName = "details" or topName = "library"
                goBack()
                return true
            end if
        end if
        ' top-level screens: don't exit the channel accidentally from login/setup
        return false
    end if
    return false
end function

sub handleDeepLinkResponse(resp as Object, id as String)
    if not resp.ok
        showToast(FirstNonEmpty(resp.error, "That title is not on this server"))
        m.pendingLink = invalid
        return
    end if
    j = resp.json
    if id = "deeplink-search" and type(j) = "roAssociativeArray"
        mt = ""
        if m.pendingLink <> invalid then mt = LCase(AsStr(m.pendingLink.mediaType))
        if (mt = "series" or mt = "season" or mt = "tvshow" or mt = "tv") and type(j.shows) = "roArray" and j.shows.Count() > 0
            sh = j.shows[0]
            showName = FirstNonEmpty(sh.show, sh.show_title, sh.title)
            libId = AsInt(sh.library_id)
            if IsNonEmpty(showName) and libId > 0
                ensureHomeUnder()
                openShow(libId, showName)
                m.pendingLink = invalid
                return
            end if
        end if
        if type(j.items) = "roArray" and j.items.Count() > 0
            openDeepLinkItem(j.items[0])
            m.pendingLink = invalid
            return
        end if
        if type(j.shows) = "roArray" and j.shows.Count() > 0
            sh = j.shows[0]
            showName = FirstNonEmpty(sh.show, sh.show_title, sh.title)
            libId = AsInt(sh.library_id)
            if IsNonEmpty(showName) and libId > 0
                ensureHomeUnder()
                openShow(libId, showName)
                m.pendingLink = invalid
                return
            end if
        end if
        showToast("That title is not on this server")
        m.pendingLink = invalid
        return
    end if
    if type(j) = "roAssociativeArray"
        openDeepLinkItem(j)
        m.pendingLink = invalid
        return
    end if
    showToast("That title is not on this server")
    m.pendingLink = invalid
end sub
