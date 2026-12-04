sub init()
    ApplyFont(m.top.FindNode("busyLabel"), UiBodyFont())
    ApplyFont(m.top.FindNode("bootLabel"), UiBodyFont())
    ApplyFont(m.top.FindNode("toast"), UiBodyFont())
    m.screens = m.top.FindNode("screens")
    m.busyScrim = m.top.FindNode("busyScrim")
    m.busyLabel = m.top.FindNode("busyLabel")
    m.toast = m.top.FindNode("toast")
    m.playOn = invalid
    m.playOnPending = invalid
    m.playOnAckId = ""
    m.playerNode = invalid
    m.bootOverlay = m.top.FindNode("bootOverlay")
    m.bootLabel = m.top.FindNode("bootLabel")
    m.bootVideo = m.top.FindNode("bootVideo")
    m.introDone = false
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
    ' 1.0.23: same-network switch (server 2.9.5). m.lanUrl is the direct address in
    ' use, "" when the saved address is; m.lanWas is one that was dropped, so
    ' requests still in flight to it can be sent again.
    m.lanUrl = ""
    m.lanWas = ""
    m.lanCandidate = ""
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
    ' One-time rename migration. Rewrites the stored address only; the session is
    ' left alone because it is the same server answering on a new name.
    renamed = RenamedServer(server)
    if renamed <> ""
        FocusLog("server renamed " + server + " -> " + renamed)
        server = renamed
        RegSet("server_url", server)
    end if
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
        startIntro()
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

' The intro plays over the splash while the home screen builds behind both. It is
' deliberately not allowed to hold the reveal on its own - finishBoot() waits for
' whichever of (home ready, intro finished) is LAST, but the 15s guard still wins,
' so a video that never starts cannot strand the channel on its own logo.
sub startIntro()
    if m.bootVideo = invalid
        m.introDone = true
        return
    end if
    ' The Video node will not play from pkg:/ - it buffers for ever with no error
    ' (confirmed on a Roku TV: state goes none -> buffering and never moves, with
    ' faststart ruled out). The package is read-only and the video pipeline needs a
    ' real file, so copy it to tmp:/ once per launch and play from there. 600 KB.
    src = "pkg:/videos/intro.mp4"
    dst = "tmp:/intro.mp4"
    if not CopyFile(src, dst)
        FocusLog("intro: could not copy to tmp:; skipping")
        m.introDone = true
        return
    end if
    c = CreateObject("roSGNode", "ContentNode")
    c.url = dst
    c.streamformat = "mp4"
    c.title = "MOXMUS"
    m.bootVideo.observeField("state", "onIntroState")
    m.bootVideo.content = c
    m.bootVideo.visible = true
    m.bootVideo.control = "play"
    ' The Video node needs focus to actually start on this firmware: without it the
    ' state goes none -> buffering and stays there for ever, with no error. The
    ' channel's own PlayerScreen has always called SetFocus on its Video for the same
    ' reason. Focus is handed back to the screen underneath in endIntro().
    m.bootVideo.SetFocus(true)
    ' Hard cap. The intro is a nicety; the home screen is the product. If no picture
    ' has appeared by the time this fires, give up and reveal. Without it a video
    ' that never leaves "buffering" holds the launch until the 15s guard - which is
    ' exactly what 1.0.32-1.0.35 did on a Roku TV.
    m.introCap = createObject("roSGNode", "Timer")
    m.introCap.duration = 1.5
    m.introCap.repeat = false
    m.introCap.observeField("fire", "onIntroCap")
    m.introCap.control = "start"
    FocusLog("intro: play requested, state=" + AsStr(m.bootVideo.state))
end sub

sub onIntroCap()
    if m.introDone = true then return
    st = "none"
    if m.bootVideo <> invalid then st = AsStr(m.bootVideo.state)
    if st = "playing"
        ' It is running: let it finish on its own, but do not wait for ever.
        m.introCap.duration = 5
        m.introCap.control = "start"
        return
    end if
    FocusLog("intro: no picture after 1.5s (state=" + st + ") - carrying on without it")
    endIntro()
end sub

sub onIntroState()
    if m.bootVideo = invalid then return
    st = AsStr(m.bootVideo.state)
    FocusLog("intro state=" + st + " err=" + AsStr(m.bootVideo.errorCode) + " " + AsStr(m.bootVideo.errorMsg))
    if st = "finished" or st = "error"
        if st = "error" then FocusLog("intro video failed; carrying on")
        endIntro()
    end if
end sub

' Stop the video and release the decoder. Called when it finishes, on any key, and
' before the overlay fades - the player needs that decoder straight afterwards.
sub endIntro()
    if m.introDone = true then return
    m.introDone = true
    if m.introCap <> invalid then m.introCap.control = "stop"
    if m.bootVideo <> invalid
        m.bootVideo.control = "stop"
        m.bootVideo.content = invalid
        m.bootVideo.visible = false
    end if
    ' Give focus back, or the remote does nothing on the screen that is revealed.
    n = currentScreenNode()
    if n <> invalid then n.SetFocus(true)
    finishBoot("intro done")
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
    ' Wait for the intro unless this is the guard timing out or the intro itself.
    if m.introDone <> true and why <> "guard timeout" and why <> "intro done"
        FocusLog("boot: home ready, waiting for the intro")
        return
    end if
    if m.bootVideo <> invalid and m.bootVideo.visible = true
        m.bootVideo.control = "stop"
        m.bootVideo.content = invalid
        m.bootVideo.visible = false
    end if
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

' ---------------------------------------------------------------------------
' 1.0.23: same network. A Roku at home normally reaches the server through its
' public name, out to the internet and back. Server 2.9.5 says when that is
' happening and gives its own address on the home network; if that address
' answers for this account, the channel uses it for the rest of this run.
' Nothing is saved: the stored server stays the public name, so the channel
' still works away from home, and the check runs again at every launch.
' ---------------------------------------------------------------------------
sub checkSameNetwork()
    if m.lanUrl <> "" then return
    if not IsNonEmpty(m.global.session) or not IsNonEmpty(m.global.serverUrl) then return
    ' Already on a plain local address: nothing shorter to switch to.
    if LCase(AsStr(m.global.serverUrl)).Left(8) <> "https://" then return
    apiGet("/api/same-network", "samenet")
end sub

sub onSameNetwork(resp as Object)
    if resp.ok <> true or type(resp.json) <> "roAssociativeArray" then return
    if resp.json.same <> true then return
    u = AsStr(resp.json.url).Trim()
    while u.Right(1) = "/"
        u = u.Left(u.Len() - 1)
    end while
    ' The session token is about to be sent there, so only a literal private
    ' address over plain http is accepted - never a name or a public address.
    if not IsPrivateLanUrl(u)
        FocusLog("same network: refused address " + u)
        return
    end if
    if u = AsStr(m.global.serverUrl) then return
    m.lanCandidate = u
    apiRequest("GET", u + "/api/me", invalid, "samenet-probe", invalid, 4000)
end sub

sub onSameNetworkProbe(resp as Object)
    cand = m.lanCandidate
    m.lanCandidate = ""
    if cand = "" or m.lanUrl <> "" then return
    if resp.ok <> true or type(resp.json) <> "roAssociativeArray"
        FocusLog("same network: " + cand + " did not answer (" + AsStr(resp.status) + ")")
        return
    end if
    ' Same account on the other address means it is the same server.
    if not IsNonEmpty(m.global.username) or LCase(AsStr(resp.json.username)) <> LCase(AsStr(m.global.username))
        FocusLog("same network: " + cand + " answered as someone else")
        return
    end if
    if not IsNonEmpty(m.global.session) then return
    m.global.publicUrl = m.global.serverUrl
    m.global.serverUrl = cand
    m.lanUrl = cand
    m.lanWas = ""
    FocusLog("same network: using " + cand)
    showToast("On your home network - connected straight to the server")
end sub

' Back to the saved address. Called before anything that shows, saves or signs
' in to the server address, so the direct one can never be written to the registry.
sub dropLan()
    if m.lanUrl = "" then return
    m.lanWas = m.lanUrl
    m.lanUrl = ""
    if IsNonEmpty(m.global.publicUrl) then m.global.serverUrl = m.global.publicUrl
    m.global.publicUrl = ""
end sub

' A request to the direct address that never got an answer: drop the direct
' address and send the same request to the saved one. True when it was re-sent.
function retryOffLan(event as Object, resp as Object) as Boolean
    if resp.status > 0 or not IsNonEmpty(resp.url) then return false
    if AsStr(resp.id) = "samenet-probe" then return false
    lan = m.lanUrl
    if lan = "" then lan = m.lanWas
    if lan = "" then return false
    u = AsStr(resp.url)
    if u.Left(lan.Len() + 1) <> lan + "/" then return false
    if m.lanUrl <> ""
        FocusLog("same network: " + lan + " stopped answering - back to the saved address")
        dropLan()
        showToast("Home network connection lost - using the usual address")
    end if
    task = event.GetRoSGNode()
    if task = invalid or task.request = invalid then return false
    req = task.request
    method = "GET"
    if IsNonEmpty(req.method) then method = req.method
    apiRequest(method, JoinUrl(m.global.serverUrl, u.Mid(lan.Len())), req.body, AsStr(req.id))
    return true
end function

sub clearSession()
    stopPlayOn()
    dropLan()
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
    ' A newly chosen server replaces any direct address in use.
    m.lanUrl = ""
    m.lanWas = ""
    m.global.publicUrl = ""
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
    if name = "photos" then return "PhotosScreen"   ' 1.0.38: photo libraries (server 2.11.0)
    return "HomeScreen"
end function

sub goBack()
    if m.stack.Count() <= 1 then return
    top = m.stack.Pop()
    if top.name = "player"
        if top.node <> invalid and top.node.HasField("teardown") then top.node.teardown = true
        setPlayOnPlaying(invalid)
        m.playerNode = invalid
        ' A request still unacked when the viewer backs out never gets an answer
        ' otherwise, and the phone would sit on "waiting".
        if IsNonEmpty(m.playOnAckId) then onPlayOnStarted(false, "Closed on the TV")
    end if
    m.screens.RemoveChild(top.node)
    prev = m.stack[m.stack.Count() - 1]
    prev.node.visible = true
    prev.node.SetFocus(true)
    if prev.node.HasField("shown") then prev.node.shown = true
    if prev.node.HasField("resumed") then prev.node.resumed = true
end sub

sub openSetup()
    dropLan()
    showScreen("setup", { url: m.global.serverUrl }, true)
end sub

sub openLogin()
    dropLan()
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
    if IsPhotoLibrary(lib)
        showScreen("photos", { library: lib }, false)   ' 1.0.38
        return
    end if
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
    ' Watch the player so a play-on request is acked on the real outcome, and so the
    ' phone's target list can show what this Roku is playing.
    n = currentScreenNode()
    if n <> invalid and n.HasField("playState")
        m.playerNode = n
        n.observeField("playState", "onPlayerPlayState")
    end if
    if item <> invalid
        setPlayOnPlaying({ item_id: AsInt(item.id), position_s: 0, paused: false, title: ItemTitle(item) })
    end if
end sub

' Tear down a player screen that is already open, whoever started it.
sub closeOpenPlayer()
    if m.stack = invalid or m.stack.Count() = 0 then return
    top = m.stack[m.stack.Count() - 1]
    if top.name <> "player" then return
    FocusLog("play-on: replacing the player that is already open")
    ' Any earlier request still waiting on an answer is finished off here, otherwise
    ' the phone that sent it would sit on "waiting" for ever.
    if IsNonEmpty(m.playOnAckId) then onPlayOnStarted(false, "Replaced by a newer request")
    setPlayOnPlaying(invalid)
    m.playerNode = invalid
    ' Stop it before detaching: a detached Video node still holds the decoder.
    if top.node <> invalid and top.node.HasField("teardown") then top.node.teardown = true
    m.stack.Pop()
    m.screens.RemoveChild(top.node)
    if m.stack.Count() > 0
        prev = m.stack[m.stack.Count() - 1]
        prev.node.visible = true
        if prev.node.HasField("shown") then prev.node.shown = true
    end if
end sub

sub onPlayerPlayState()
    if m.playerNode = invalid then return
    st = AsStr(m.playerNode.playState)
    if st = "" then return
    if st = "playing"
        onPlayOnStarted(true, "")
    else if st.Left(7) = "failed:"
        onPlayOnStarted(false, st.Mid(7).Trim())
    end if
end sub

sub apiGet(path as String, id as String, cbNode = invalid as Object)
    apiRequest("GET", path, invalid, id, cbNode)
end sub

sub apiPost(path as String, body as Object, id as String, cbNode = invalid as Object)
    apiRequest("POST", path, body, id, cbNode)
end sub

sub apiRequest(method as String, path as String, body as Object, id as String, cbNode = invalid as Object, timeoutMs = 0 as Integer)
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
    if timeoutMs > 0 then req.timeout = timeoutMs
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
    if retryOffLan(event, resp) then return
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
        checkSameNetwork()
    else if a = "clearsession" then
        clearSession()
    end if
end sub


' --- MS-104: "Play on TV" ------------------------------------------------------
' The phone asks the server to start a title here. The listener runs for as long as
' the channel is open and signed in, on every screen including the player.
sub startPlayOn()
    if m.playOn = invalid
        m.playOn = createObject("roSGNode", "PlayOnTask")
        m.playOn.observeField("command", "onPlayOnCommand")
    end if
    if not IsNonEmpty(m.global.session) or not IsNonEmpty(m.global.serverUrl)
        stopPlayOn()
        return
    end if
    m.playOn.serverUrl = m.global.serverUrl
    m.playOn.session = m.global.session
    m.playOn.device = PlayOnDeviceId()
    m.playOn.deviceName = PlayOnDeviceName()
    m.playOn.appVersion = AppVersion()
    if m.playOn.enabled <> true
        m.playOn.enabled = true
        m.playOn.control = "RUN"
        FocusLog("play-on: listening as " + PlayOnDeviceName() + " (" + PlayOnDeviceId() + ")")
    end if
end sub

sub stopPlayOn()
    if m.playOn = invalid then return
    m.playOn.enabled = false
end sub

' Tell the server what is on screen here, so the phone can show it.
sub setPlayOnPlaying(info as Object)
    if m.playOn = invalid then return
    if info = invalid
        m.playOn.playing = {}
    else
        m.playOn.playing = info
    end if
end sub

sub onPlayOnCommand()
    c = m.playOn.command
    if type(c) <> "roAssociativeArray" or not IsNonEmpty(AsStr(c.id)) then return
    action = LCase(AsStr(c.action))
    if action <> "play"
        ' The shape allows pause/resume/seek/stop; this channel only does play so far.
        playOnAck(AsStr(c.id), "failed", "Not supported by this app version")
        return
    end if
    id = AsInt(c.item_id)
    if id = 0
        playOnAck(AsStr(c.id), "failed", "No title in the request")
        return
    end if
    ' The command carries an id, not the item, so fetch it before opening the player.
    m.playOnPending = c
    apiGet("/api/items/" + AsStr(id) + "?" + AsStr(m.global.capsQuery), "playon-item")
end sub

sub onPlayOnItem(resp as Object)
    c = m.playOnPending
    m.playOnPending = invalid
    if c = invalid then return
    if resp = invalid or not resp.ok or type(resp.json) <> "roAssociativeArray"
        playOnAck(AsStr(c.id), "failed", FirstNonEmpty(AsStr(resp.error), "Could not open that title"))
        return
    end if
    it = resp.json
    opts = { resume: true }
    if c.from_start = true
        opts.resume = false
        opts.start = 0
    else if AsFloat(c.start_s) > 0
        opts.resume = false
        opts.start = Int(AsFloat(c.start_s))
    end if
    if AsInt(c.audio) > 0 then opts.audio = AsInt(c.audio)
    if IsNonEmpty(AsStr(c.sub)) then opts.subKey = AsStr(c.sub)
    ' Replace a title that is already playing, as the contract requires. Roku has one
    ' Video decoder: pushing a second player on top of a running one gives
    ' "player: only one playing instance supported" and both fail. Closed BEFORE the
    ' new ack id is taken, so the teardown does not mark the new request failed.
    closeOpenPlayer()
    m.playOnAckId = AsStr(c.id)
    from = AsStr(c.from)
    if from = "" then from = "your phone"
    showToast("Starting " + ItemTitle(it) + " from " + from)
    openPlayer(it, opts)
end sub

' The player reports back once there is a picture (or that it could not start), which
' is what the phone waits on - acking at open would claim success too early.
sub onPlayOnStarted(ok as Boolean, detail as String)
    if not IsNonEmpty(m.playOnAckId) then return
    id = m.playOnAckId
    m.playOnAckId = ""
    if ok
        playOnAck(id, "playing", "")
    else
        playOnAck(id, "failed", detail)
    end if
end sub

sub playOnAck(id as String, state as String, detail as String)
    if not IsNonEmpty(id) then return
    apiPost("/api/play-on/ack", { id: id, state: state, detail: detail }, "playon-ack")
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
        checkSameNetwork()
        startPlayOn()
        return
    end if
    if id = "playon-item"
        onPlayOnItem(resp)
        return
    end if
    if id = "playon-ack"
        return
    end if
    if id = "samenet"
        onSameNetwork(resp)
        return
    end if
    if id = "samenet-probe"
        onSameNetworkProbe(resp)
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
    ' Any key skips the intro. An unskippable 12s logo on every launch is the kind
    ' of thing people come to hate.
    if press and m.bootOverlay <> invalid and m.bootOverlay.visible = true and m.introDone <> true
        FocusLog("intro skipped by " + key)
        endIntro()
        return true
    end if
    if not press then return false
    if key = "back"
        if m.stack.Count() > 1
            topName = m.stack[m.stack.Count() - 1].name
            if topName = "player" or topName = "details" or topName = "library"
                goBack()
            else if topName = "photos"
                ' 1.0.38: the Photos screen closes its viewer / goes up a folder first; only then leave it.
                node = m.stack[m.stack.Count() - 1].node
                handled = false
                if node <> invalid then handled = node.callFunc("photosBack")
                if handled <> true then goBack()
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
