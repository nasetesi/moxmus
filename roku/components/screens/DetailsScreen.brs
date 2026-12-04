sub init()
    m.poster = m.top.FindNode("poster")
    m.backdrop = m.top.FindNode("backdrop")
    m.title = m.top.FindNode("title")
    m.titleShadow1 = m.top.FindNode("titleShadow1")
    m.titleShadow2 = m.top.FindNode("titleShadow2")
    m.meta = m.top.FindNode("meta")
    m.plot = m.top.FindNode("plot")
    m.actions = m.top.FindNode("actions")
    titleFont = HeroTitleFont()
    ApplyFont(m.title, titleFont)
    ApplyFont(m.titleShadow1, titleFont)
    ApplyFont(m.titleShadow2, titleFont)
    ApplyFont(m.meta, HeroFactsFont())
    ApplyFont(m.plot, HeroPlotFont())
    for each nm in ["playLabel", "startLabel", "watchedLabel", "moreLabel", "waysLabel"]
        ApplyFont(m.top.FindNode(nm), UiKeyFont())
    end for
    ApplyFont(m.overlayTitle, UiTitleFont())
    ApplyFont(m.overlayPlot, HeroPlotFont())
    ApplyFont(m.overlayHint, UiBodyFont())
    m.playLabel = m.top.FindNode("playLabel")
    m.playBg = m.top.FindNode("playBg")
    m.btnPlay = m.top.FindNode("btnPlay")
    m.btnWatched = m.top.FindNode("btnWatched")
    m.btnStart = m.top.FindNode("btnStart")
    m.startBg = m.top.FindNode("startBg")
    m.startLabel = m.top.FindNode("startLabel")
    m.btnMore = m.top.FindNode("btnMore")
    m.moreBg = m.top.FindNode("moreBg")
    m.moreLabel = m.top.FindNode("moreLabel")
    m.plotOverlay = m.top.FindNode("plotOverlay")
    m.overlayTitle = m.top.FindNode("overlayTitle")
    m.overlayPlot = m.top.FindNode("overlayPlot")
    m.overlayHint = m.top.FindNode("overlayHint")
    ' 1.0.23: other ways to watch
    m.btnWays = m.top.FindNode("btnWays")
    m.waysBg = m.top.FindNode("waysBg")
    m.waysLabel = m.top.FindNode("waysLabel")
    m.waysNote = m.top.FindNode("waysNote")
    m.waysOverlay = m.top.FindNode("waysOverlay")
    m.waysTitle = m.top.FindNode("waysTitle")
    m.waysList = m.top.FindNode("waysList")
    ApplyFont(m.waysTitle, UiTitleFont())
    ApplyFont(m.waysList, UiKeyFont())
    ApplyFont(m.top.FindNode("waysHint"), UiBodyFont())
    ApplyFont(m.waysNote, UiBodyFont())
    if m.waysList <> invalid then m.waysList.observeField("itemSelected", "onWaySelected")
    m.ways = []
    m.showWays = false
    m.wayClock = invalid
    m.fullPlot = ""
    m.actionList = []
    m.actionSig = ""
    m.wantFocusNode = invalid
    m.actionFocusTimer = m.top.FindNode("actionFocusTimer")
    if m.actionFocusTimer <> invalid then m.actionFocusTimer.observeField("fire", "onActionFocusTimer")
    m.showStart = false
    m.showMore = false
    m.watchedPending = false
    m.watchedWas = false
    m.watchedWant = false
    m.watchedBg = m.top.FindNode("watchedBg")
    m.watchedLabel = m.top.FindNode("watchedLabel")
    m.pbInfo = m.top.FindNode("pbInfo")
    m.eps = m.top.FindNode("eps")
    m.seasonLabel = m.top.FindNode("seasonLabel")
    m.item = invalid
    m.showData = invalid
    m.episodes = []
    syncActions()
    m.btnPlay.SetFocus(true)
    m.eps.observeField("rowItemSelected", "onEpSelect")
    paint()
    m.top.observeField("focusedChild", "paint")
    ' The buttons sit inside the actions LayoutGroup, so moving between them never
    ' changes the SCREEN's focusedChild - paint() never ran and the focus highlight
    ' appeared frozen on Resume. Observe the group that actually changes.
    m.actions.observeField("focusedChild", "paint")
end sub

sub onShown()
    onResumed()
end sub

sub onResumed()
    m.btnPlay.SetFocus(true)
    ' refresh progress
    reload()
end sub

sub onParams()
    p = m.top.params
    if p = invalid then return
    if IsNonEmpty(p.show)
        m.showName = p.show
        m.libraryId = AsInt(p.libraryId)
        Busy(m.top, "Loading...")
        Api(m.top, { method: "GET", path: "/api/show?library_id=" + AsStr(m.libraryId) + "&show=" + UrlEncode(m.showName), id: "show" })
        return
    end if
    if p.item <> invalid
        m.item = p.item
        paintItem(m.item)
        if AsInt(m.item.id) > 0 then loadItem(AsInt(m.item.id))
    end if
end sub

sub reload()
    if m.item <> invalid and AsInt(m.item.id) > 0 then loadItem(AsInt(m.item.id))
end sub

sub loadItem(id as Integer)
    q = "/api/items/" + AsStr(id) + "?" + m.global.capsQuery
    Api(m.top, { method: "GET", path: q, id: "item" })
end sub

sub onHttp()
    resp = m.top.httpResponse
    if resp = invalid then return
    if resp.id = "show" or resp.id = "item" then BusyOff(m.top)
    if not resp.ok
        if resp.id = "watched"
            ' The optimistic flip has to be undone, and the generic
            ' "Could not load details" would be wrong here.
            revertWatched(FirstNonEmpty(resp.error, "Could not update watched state"))
            return
        end if
        Toast(m.top, FirstNonEmpty(resp.error, "Could not load details"))
        return
    end if
    if resp.id = "show" then paintShow(resp.json)
    if resp.id = "item"
        m.item = resp.json
        paintItem(m.item)
    end if
    if resp.id = "watched"
        ' Already applied optimistically - settle on the value we asked for rather
        ' than flipping again, which would undo it.
        m.actionList = []
    m.actionSig = ""
    m.wantFocusNode = invalid
    m.actionFocusTimer = m.top.FindNode("actionFocusTimer")
    if m.actionFocusTimer <> invalid then m.actionFocusTimer.observeField("fire", "onActionFocusTimer")
    m.showStart = false
    m.showMore = false
    m.watchedPending = false
        if m.item <> invalid
            m.item.watched = m.watchedWant
            setWatchedLabel()
        end if
    end if
end sub

sub paintShow(data as Object)
    m.showData = data
    title = FirstNonEmpty(data.show, m.showName)
    tmdb = data.tmdb
    overview = ""
    backdrop = ""
    if type(tmdb) = "roAssociativeArray"
        overview = FirstNonEmpty(tmdb.overview, "")
        backdrop = FirstNonEmpty(tmdb.backdrop, "")
        if IsNonEmpty(tmdb.title) then title = tmdb.title
        if data.rating = invalid and tmdb.rating <> invalid then data.rating = tmdb.rating
        if data.runtime = invalid and tmdb.runtime <> invalid then data.runtime = tmdb.runtime
        if data.genres = invalid and tmdb.genres <> invalid then data.genres = tmdb.genres
        if data.certification = invalid and tmdb.certification <> invalid then data.certification = tmdb.certification
    end if
    setDetailsTitle(title)
    m.meta.text = ItemFacts(data)
    m.plot.text = overview
    layoutDetails()
    poster = FirstNonEmpty(data.poster, "")
    m.poster.uri = ThumbUrl(m.global.serverUrl, poster, m.global.session)
    m.backdrop.uri = ThumbUrl(m.global.serverUrl, FirstNonEmpty(backdrop, poster), m.global.session)
    nxt = data.next
    if type(nxt) = "roAssociativeArray"
        m.item = nxt
        m.playLabel.text = "Resume"
        if AsFloat(nxt.position) <= 0 then m.playLabel.text = "Play  " + EpCode(nxt)
    end if
    ' episode row: all episodes of first unfinished season, or season 1
    m.episodes = []
    content = CreateObject("roSGNode", "ContentNode")
    row = content.CreateChild("ContentNode")
    seasons = data.seasons
    if type(seasons) = "roArray"
        for each se in seasons
            if type(se.episodes) = "roArray"
                for each ep in se.episodes
                    n = row.CreateChild("ContentNode")
                    ' details list uses stills (2.5.8/2.5.10: episode lists still use stills)
                    hash = FirstNonEmpty(ep.thumb, CardPoster(ep, true), SeriesPoster(ep))
                    SetPosterUrls(n, ThumbUrl(m.global.serverUrl, hash, m.global.session))
                    n.addFields({ progressPct: ProgressPct(ep) })
                    m.episodes.Push(ep)
                end for
            end if
        end for
    end if
    if m.episodes.Count() > 0
        m.eps.content = content
        m.eps.visible = true
        m.seasonLabel.visible = true
        m.seasonLabel.text = "Episodes"
    end if
    m.pbInfo.text = ""
    setWatchedLabel()
    m.btnPlay.SetFocus(true)
end sub

sub paintItem(it as Object)
    if it = invalid then return
    setDetailsTitle(ItemTitle(it))
    m.meta.text = ItemFacts(it)
    m.plot.text = ItemOverview(it)
    layoutDetails()
    hash = ""
    if AsStr(it.kind) = "episode"
        hash = FirstNonEmpty(SeriesPosterOnly(it), SeriesPoster(it), it.poster, it.thumb)
    else
        hash = FirstNonEmpty(it.poster, it.thumb)
    end if
    m.poster.uri = ThumbUrl(m.global.serverUrl, hash, m.global.session)
    m.backdrop.uri = ThumbUrl(m.global.serverUrl, ItemBackdrop(it), m.global.session)
    resumable = (AsFloat(it.position) > 0 and AsFloat(it.duration) > 0)
    if resumable
        m.playLabel.text = "Resume  " + FormatClock(AsFloat(it.position))
    else
        m.playLabel.text = "Play"
    end if
    ' "Play from start" only means something when Resume would skip ahead.
    m.showStart = resumable
    ' "Read more" only when the synopsis is long enough that 4 lines clip it.
    m.fullPlot = ItemOverview(it)
    m.showMore = (Len(m.fullPlot) > 210)
    syncActions()
    syncWays(it)
    pb = it.playback
    info = []
    if type(pb) = "roAssociativeArray"
        if pb.direct = true then info.Push("Direct Play")
        ' Not advertised while RemuxEnabled() is false - the badge promised a
        ' delivery path the player will never take.
        if pb.remux = true and RemuxEnabled() then info.Push("Remux ready")
        if IsNonEmpty(pb.hdr) then info.Push(pb.hdr)
        ' "Transcode up to <profile>" deliberately not shown: it is an internal
        ' delivery detail. The viewer picks quality in the player (Up), which uses
        ' pickProfile() / ProfileHeight() rather than this line.
    end if
    m.pbInfo.text = JoinSep(info, "  -  ")
    setWatchedLabel()
end sub


sub setDetailsTitle(title as String)
    ' Was a fixed HeroTitleFont() set once in init(), so anything longer than about
    ' two lines at 119px was ellipsized - the Lord of the Rings titles among them.
    ' Same two-step rule as the hero; 70px is the wrapped size at this narrower
    ' width (1100px holds 50 characters over two lines at 70).
    m.titleH = FitTitleLabels([m.title, m.titleShadow1, m.titleShadow2], title, 1100, 2, [119, 70, 60, 52])
end sub

' Same rule as the home hero: the facts row, synopsis, buttons and the delivery line
' are fixed, and only the title moves - upward from a constant baseline.
sub layoutDetails()
    METAY = 366          ' facts row - fixed
    GAP = 24
    h = AsInt(m.titleH)
    if h < 40 then h = 125
    if h > METAY - GAP - 40 then h = METAY - GAP - 40
    ty = METAY - GAP - h
    if ty < 40 then ty = 40
    if m.title <> invalid then m.title.translation = [620, ty]
    if m.titleShadow1 <> invalid then m.titleShadow1.translation = [620, ty + 2]
    if m.titleShadow2 <> invalid then m.titleShadow2.translation = [622, ty + 6]
    if m.meta <> invalid then m.meta.translation = [620, METAY]
    if m.plot <> invalid then m.plot.translation = [620, 420]
    if m.actions <> invalid then m.actions.translation = [620, 576]
    ' The delivery line gives up its row to "Other ways to watch" when that shows.
    if m.pbInfo <> invalid
        if m.showWays = true
            m.pbInfo.translation = [620, 736]
        else
            m.pbInfo.translation = [620, 656]
        end if
    end if
end sub

' 1.0.23: "Other ways to watch". The server lists every copy of the title in
' item details (`ways`, 2.9.3), best first; lists already hand out the preferred
' copy, so this only matters to someone who wants a different one.
sub syncWays(it as Object)
    m.ways = ItemWays(it)
    m.showWays = (m.ways.Count() > 1)
    if m.btnWays = invalid then return
    if m.showWays
        if m.ways.Count() > 2
            m.waysLabel.text = "Other ways to watch"
        else
            m.waysLabel.text = "Another way to watch"
        end if
        ' Say where this copy plays from when there is a real choice of share.
        note = ""
        cur = invalid
        srcs = {}
        for each w in m.ways
            if type(w) = "roAssociativeArray"
                srcs[AsStr(w.source)] = true
                if w.current = true then cur = w
            end if
        end for
        if cur <> invalid and srcs.Count() > 1 and IsNonEmpty(cur.source)
            note = "Playing from " + AsStr(cur.source)
            if cur.online = false
                note = note + ", which is offline right now"
            else if AsStr(cur.speed) = "fast"
                note = note + ", the faster connection"
            else if AsStr(cur.speed) = "slow"
                note = note + ", a slower connection"
            end if
        end if
        if m.waysNote <> invalid
            m.waysNote.text = note
            m.waysNote.visible = (note <> "")
        end if
        m.btnWays.visible = true
    else
        ' Never leave focus on a button that is about to disappear.
        if m.btnWays.HasFocus() and m.btnPlay <> invalid then m.btnPlay.SetFocus(true)
        m.btnWays.visible = false
        if m.waysNote <> invalid then m.waysNote.visible = false
        if m.waysOverlay <> invalid and m.waysOverlay.visible = true then closeWays()
    end if
    layoutDetails()
    paint()
end sub

sub openWays()
    if m.waysOverlay = invalid or m.waysList = invalid then return
    if m.ways.Count() < 2 then return
    content = CreateObject("roSGNode", "ContentNode")
    sel = 0
    i = 0
    for each w in m.ways
        n = content.CreateChild("ContentNode")
        n.title = WayLabel(w, m.ways)
        if type(w) = "roAssociativeArray" and w.current = true then sel = i
        i = i + 1
    end for
    m.waysTitle.text = FirstNonEmpty(m.waysLabel.text, "Other ways to watch")
    m.waysList.content = content
    m.waysList.jumpToItem = sel
    m.waysOverlay.visible = true
    m.waysList.SetFocus(true)
end sub

sub closeWays()
    if m.waysOverlay = invalid then return
    m.waysOverlay.visible = false
    if m.btnWays <> invalid and m.btnWays.visible
        m.btnWays.SetFocus(true)
    else if m.btnPlay <> invalid
        m.btnPlay.SetFocus(true)
    end if
    paint()
end sub

sub onWaySelected()
    if m.waysOverlay = invalid or m.waysOverlay.visible <> true then return
    chooseWay(AsInt(m.waysList.itemSelected))
end sub

' Reached from the list's itemSelected and, on firmware where the list does not
' consume OK, from onKeyEvent - the debounce makes a double fire harmless.
sub chooseWay(i as Integer)
    if i < 0 or i >= m.ways.Count() then return
    if m.wayClock <> invalid and m.wayClock.TotalMilliseconds() < 700 then return
    m.wayClock = CreateObject("roTimespan")
    w = m.ways[i]
    if type(w) <> "roAssociativeArray" then return
    if w.online = false
        Toast(m.top, "That copy is offline right now")
        return
    end if
    closeWays()
    if w.current = true or AsInt(w.id) = 0 then return
    if m.item <> invalid and AsInt(m.item.id) = AsInt(w.id) then return
    ' Same title, another file: stay on this page and load that copy into it.
    Busy(m.top, "Loading...")
    loadItem(AsInt(w.id))
end sub

sub setWatchedLabel()
    if m.item <> invalid and m.item.watched = true
        m.watchedLabel.text = "Mark unwatched"
    else
        m.watchedLabel.text = "Mark watched"
    end if
end sub

sub paint()
    ' btnPlay is the primary action: purple when idle. Everything else is neutral.
    btns = actionButtons()
    for each b in btns
        focused = (b.node <> invalid and b.node.HasFocus())
        if focused
            b.bg.uri = BtnPatchFocus()
            b.bg.blendColor = BtnFocusFill()
            b.bg.opacity = 1.0
            b.label.color = BtnFocusText()
        else
            ' Idle buttons are glass. The primary keeps the brand purple as a tint
            ' through it; the rest tint white so they read as plain outlines.
            b.bg.uri = BtnPatchIdle()
            b.bg.opacity = 1.0
            if b.primary = true
                b.bg.blendColor = BtnPrimaryFill()
            else
                b.bg.blendColor = "0xFFFFFFFF"
            end if
            b.label.color = BtnText()
        end if
    end for
    if m.btnWays <> invalid and m.waysBg <> invalid and m.waysLabel <> invalid
        if m.btnWays.HasFocus()
            m.waysBg.uri = BtnPatchFocus()
            m.waysBg.blendColor = BtnFocusFill()
            m.waysBg.opacity = 1.0
            m.waysLabel.color = BtnFocusText()
        else
            m.waysBg.uri = BtnPatchIdle()
            m.waysBg.blendColor = "0xFFFFFFFF"
            m.waysBg.opacity = 1.0
            m.waysLabel.color = BtnText()
        end if
    end if
end sub

' Rebuilds the actions row. A LayoutGroup reserves space for children that are
' merely invisible, which left a gap where a hidden button used to be - so buttons
' that should not show are detached from the group entirely.
sub syncActions()
    if m.actions = invalid then return
    all = [
        { node: m.btnPlay,    bg: m.playBg,    label: m.playLabel,    primary: true,  w: 260, show: true },
        { node: m.btnStart,   bg: m.startBg,   label: m.startLabel,   primary: false, w: 280, show: (m.showStart = true) },
        { node: m.btnWatched, bg: m.watchedBg, label: m.watchedLabel, primary: false, w: 280, show: true },
        { node: m.btnMore,    bg: m.moreBg,    label: m.moreLabel,    primary: false, w: 220, show: (m.showMore = true) }
    ]
    ' Lay the row out by hand. A LayoutGroup reserves space for invisible children
    ' (that was the gap), and detaching them to avoid it drops focus - which locked
    ' the screen up. Positioning keeps every node attached and focusable.
    x = 0
    gap = 20
    m.actionList = []
    for each b in all
        if b.node = invalid then continue for
        if b.show
            b.node.visible = true
            b.node.translation = [x, 0]
            x = x + b.w + gap
            m.actionList.Push(b)
        else
            b.node.visible = false
            ' Park it off to the side so it can never be hit or drawn.
            b.node.translation = [-4000, 0]
        end if
    end for
    ' If focus is sitting on a button we just hid, it would keep focus while being
    ' excluded from the list - index -1, every key ignored, screen locked. This is
    ' the "mark watched, go back, reopen" case: the resume position is gone, so
    ' "Play from start" disappears out from under the focus.
    foc = focusedActionNode()
    if foc <> invalid
        stillShown = false
        for each b in m.actionList
            if b.node.isSameNode(foc) then stillShown = true
        end for
        if not stillShown and m.actionList.Count() > 0
            m.actionList[0].node.SetFocus(true)
        end if
    end if
    if m.actionList.Count() = 0 and m.btnPlay <> invalid
        ' Belt and braces: Play is always valid, so the row can never be empty.
        m.btnPlay.visible = true
        m.btnPlay.translation = [0, 0]
        m.actionList.Push({ node: m.btnPlay, bg: m.playBg, label: m.playLabel, primary: true, w: 260, show: true })
    end if
    paint()
end sub

function focusedActionNode() as Object
    for each nm in [m.btnPlay, m.btnStart, m.btnWatched, m.btnMore]
        if nm <> invalid and nm.HasFocus() then return nm
    end for
    return invalid
end function

function actionButtons() as Object
    if m.actionList <> invalid and m.actionList.Count() > 0 then return m.actionList
    ' Self-heal. The list going empty used to dead-end every Left/Right and lock the
    ' screen; Play and Mark watched always exist, so rebuild from them.
    if m.btnPlay = invalid then return []
    syncActions()
    if m.actionList <> invalid and m.actionList.Count() > 0 then return m.actionList
    return [{ node: m.btnPlay, bg: m.playBg, label: m.playLabel, primary: true, w: 260, show: true }]
end function

function focusedActionIndex(btns as Object) as Integer
    i = 0
    while i < btns.Count()
        if btns[i].node.HasFocus() then return i
        i = i + 1
    end while
    return -1
end function

sub focusAction(i as Integer)
    btns = actionButtons()
    if i < 0 or i >= btns.Count() then return
    btns[i].node.SetFocus(true)
    paint()
end sub

sub onEpSelect()
    idx = m.eps.rowItemSelected
    if type(idx) <> "roArray" or idx.Count() < 2 then return
    i = idx[1]
    if i >= 0 and i < m.episodes.Count()
        Nav(m.top, { action: "details", item: m.episodes[i] })
    end if
end sub

sub playNow()
    if m.item = invalid then return
    Nav(m.top, { action: "player", item: m.item, options: { resume: true } })
end sub

sub playFromStart()
    if m.item = invalid then return
    Nav(m.top, { action: "player", item: m.item, options: { resume: false, position: 0 } })
end sub

sub openPlot()
    if m.plotOverlay = invalid then return
    ' Same treatment as the page title, at the overlay's scale: wrap to a second row
    ' rather than clip, and move the synopsis down by however tall it ended up.
    th = FitTitleLabels([m.overlayTitle], ItemTitle(m.item), 1112, 2, [52, 46, 40, 36, 32])
    if m.overlayPlot <> invalid then m.overlayPlot.translation = [404, 268 + th + 16]
    m.overlayPlot.text = m.fullPlot
    m.plotOverlay.visible = true
end sub

sub closePlot()
    if m.plotOverlay = invalid then return
    m.plotOverlay.visible = false
    if m.btnMore <> invalid and m.btnMore.visible then m.btnMore.SetFocus(true)
    paint()
end sub

sub toggleWatched()
    if m.item = invalid or AsInt(m.item.id) = 0 then return
    if m.watchedPending = true then return      ' ignore repeat presses in flight
    w = true
    if m.item.watched = true then w = false
    ' Update the label straight away rather than waiting for the round trip, and
    ' remember what to undo if the server rejects it.
    m.watchedPending = true
    m.watchedWas = (m.item.watched = true)
    m.watchedWant = w
    m.item.watched = w
    setWatchedLabel()
    if w
        Toast(m.top, "Marked watched")
    else
        Toast(m.top, "Marked unwatched")
    end if
    Api(m.top, { method: "POST", path: "/api/items/" + AsStr(AsInt(m.item.id)) + "/watched", body: { watched: w }, id: "watched" })
end sub

sub revertWatched(msg as String)
    m.actionList = []
    m.actionSig = ""
    m.wantFocusNode = invalid
    m.actionFocusTimer = m.top.FindNode("actionFocusTimer")
    if m.actionFocusTimer <> invalid then m.actionFocusTimer.observeField("fire", "onActionFocusTimer")
    m.showStart = false
    m.showMore = false
    m.watchedPending = false
    if m.item = invalid then return
    m.item.watched = m.watchedWas
    setWatchedLabel()
    Toast(m.top, msg)
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false

    ' The synopsis overlay is modal: it swallows everything until dismissed.
    if m.plotOverlay <> invalid and m.plotOverlay.visible = true
        if key = "back" or key = "OK" or key = "play" then closePlot()
        return true
    end if

    ' So is the list of copies. Up/Down/OK belong to the LabelList; OK only gets
    ' here on firmware where the list did not consume it.
    if m.waysOverlay <> invalid and m.waysOverlay.visible = true
        if key = "back"
            closeWays()
        else if key = "OK" or key = "play"
            chooseWay(AsInt(m.waysList.itemFocused))
        end if
        return true
    end if

    btns = actionButtons()
    i = focusedActionIndex(btns)

    ' The "Other ways to watch" button is a row of its own under the actions.
    onWays = false
    if m.btnWays <> invalid
        if m.btnWays.visible and m.btnWays.HasFocus() then onWays = true
    end if
    if onWays
        if key = "OK" or key = "play"
            openWays()
        else if key = "up"
            focusAction(0)
        else if key = "down"
            if m.eps.visible
                m.eps.SetFocus(true)
                paint()
            end if
        else if key = "back"
            Nav(m.top, { action: "back" })
        end if
        return true
    end if

    ' Focus drifted off the row (or was never seated) - put it back rather than
    ' silently swallowing every key, which is what made the screen feel locked.
    if i < 0 and btns.Count() > 0 and not m.eps.HasFocus()
        if key = "left" or key = "right" or key = "up" or key = "OK" or key = "play"
            focusAction(0)
            return true
        end if
    end if

    if key = "right" and i >= 0
        if i < btns.Count() - 1 then focusAction(i + 1)
        return true
    else if key = "left" and i >= 0
        if i > 0 then focusAction(i - 1)
        return true
    else if key = "down" and i >= 0 and m.btnWays <> invalid and m.btnWays.visible
        m.btnWays.SetFocus(true)
        paint()
        return true
    else if key = "down" and i >= 0 and m.eps.visible
        m.eps.SetFocus(true)
        paint()
        return true
    else if key = "up" and m.eps.HasFocus()
        if m.btnWays <> invalid and m.btnWays.visible
            m.btnWays.SetFocus(true)
            paint()
        else
            focusAction(0)
        end if
        return true
    else if key = "OK" or key = "play"
        if i < 0 then return false
        n = btns[i].node
        if n.isSameNode(m.btnPlay)
            playNow()
        else if n.isSameNode(m.btnStart)
            playFromStart()
        else if n.isSameNode(m.btnWatched)
            toggleWatched()
        else if n.isSameNode(m.btnMore)
            openPlot()
        end if
        return true
    else if key = "back"
        Nav(m.top, { action: "back" })
        return true
    end if
    return false
end function
