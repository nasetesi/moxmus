' 1.0.38: photo libraries (server 2.11.0). Albums (the folders), Timeline (by month), a full-screen
' viewer and a slideshow. Everything comes from /api/photos/*; nothing here shows a location.

sub init()
    m.rail = m.top.FindNode("rail")
    m.grid = m.top.FindNode("grid")
    m.title = m.top.FindNode("title")
    m.crumbs = m.top.FindNode("crumbs")
    m.empty = m.top.FindNode("empty")
    m.hint = m.top.FindNode("hint")
    m.tabs = m.top.FindNode("tabs")
    m.tabRings = [m.top.FindNode("tabAlbumsRing"), m.top.FindNode("tabTimelineRing"), m.top.FindNode("btnSlideRing")]
    m.tabBgs = [m.top.FindNode("tabAlbumsBg"), m.top.FindNode("tabTimelineBg")]
    m.viewer = m.top.FindNode("viewer")
    m.vImage = m.top.FindNode("vImage")
    m.vVideo = m.top.FindNode("vVideo")
    m.vInfo = m.top.FindNode("vInfo")
    m.vState = m.top.FindNode("vState")
    m.slideTimer = m.top.FindNode("slideTimer")

    m.rail.observeField("selected", "onRail")
    m.grid.observeField("itemSelected", "onSelect")
    m.grid.observeField("itemFocused", "onFocused")
    m.slideTimer.observeField("fire", "onSlideTick")
    m.vVideo.observeField("state", "onVideoState")
    m.vLoadTimer = CreateObject("roSGNode", "Timer")
    m.vLoadTimer.duration = 8
    m.vLoadTimer.repeat = false
    m.vLoadTimer.observeField("fire", "onVideoLoadTimeout")
    m.vImage.observeField("loadStatus", "onImageStatus")

    m.zone = "grid"          ' grid | tabs | rail
    m.tabIdx = 0
    m.mode = "albums"        ' albums | timeline | month
    m.albumPath = ""
    m.month = ""
    m.stack = []             ' album paths above the current one
    m.tiles = []
    m.hereItems = []
    m.nextOffset = 0
    m.total = 0
    m.loadingMore = false

    m.vOpen = false
    m.vItems = []
    m.vIdx = 0
    m.vPlay = false
    m.vShownId = -1
    m.pendingSlide = false
    m.slideSecs = 5
    m.viewSeq = 0        ' which view is on screen; answers for an older view are dropped
    m.trackTag = ""      ' the list the viewer walks (for loading more)
    m.vTotal = 0
    m.vLoading = false
end sub

sub onParams()
    p = m.top.params
    if p = invalid or p.library = invalid then return
    m.lib = p.library
    m.libId = AsStr(AsInt(p.library.id))
    m.title.text = FirstNonEmpty(p.library.name, "Photos")
    showAlbums("")
end sub

sub onShown()
    focusZone()
end sub

sub onResumed()
    focusZone()
end sub

sub focusZone()
    if m.vOpen
        m.viewer.SetFocus(true)
    else if m.zone = "tabs"
        m.tabs.SetFocus(true)
    else if m.zone = "rail"
        m.rail.callFunc("focusCurrent")
    else if m.grid.visible
        m.grid.SetFocus(true)
    else
        m.tabs.SetFocus(true)
        m.zone = "tabs"
    end if
    paintTabs()
end sub

sub onRail()
    a = m.rail.selected
    if a = "home" then Nav(m.top, { action: "home" })
    if a = "search" then Nav(m.top, { action: "search" })
    if a = "settings" then Nav(m.top, { action: "settings" })
end sub

' ---------------------------------------------------------------- tabs
sub paintTabs()
    for i = 0 to 2
        on = m.zone = "tabs" and m.tabIdx = i
        m.tabRings[i].opacity = 0
        if on then m.tabRings[i].opacity = 1
    end for
    m.tabBgs[0].color = "0x1F232CFF"
    m.tabBgs[1].color = "0x1F232CFF"
    if m.mode = "albums" then m.tabBgs[0].color = "0x3A2A55FF"
    if m.mode = "timeline" or m.mode = "month" then m.tabBgs[1].color = "0x3A2A55FF"
end sub

sub activateTab()
    if m.tabIdx = 0
        m.stack = []
        showAlbums("")
    else if m.tabIdx = 1
        showTimeline()
    else
        startSlideshowHere()
    end if
end sub

' ---------------------------------------------------------------- albums
sub showAlbums(path as String)
    m.mode = "albums"
    m.albumPath = path
    m.tiles = []
    m.hereItems = []
    m.crumbs.text = PhotoCrumbs(path)
    Busy(m.top, "Loading photos...")
    m.viewSeq = m.viewSeq + 1
    Api(m.top, { method: "GET", path: "/api/photos/" + m.libId + "/albums?parent=" + UrlEncode(path), id: "ph-albums-" + AsStr(m.viewSeq) })
    paintTabs()
end sub

sub showTimeline()
    m.mode = "timeline"
    m.month = ""
    m.tiles = []
    m.crumbs.text = "Timeline"
    Busy(m.top, "Loading timeline...")
    m.viewSeq = m.viewSeq + 1
    Api(m.top, { method: "GET", path: "/api/photos/" + m.libId + "/timeline", id: "ph-timeline-" + AsStr(m.viewSeq) })
    paintTabs()
end sub

sub showMonth(month as String)
    m.mode = "month"
    m.month = month
    m.tiles = []
    m.hereItems = []
    m.crumbs.text = "Timeline   >   " + PhotoMonthLabel(month)
    loadItems(true)
    paintTabs()
end sub

' Items of the current folder (albums mode) or month. first = start over.
sub loadItems(first as Boolean)
    if first
        m.nextOffset = 0
        m.total = 0
    end if
    m.loadingMore = true
    if first then m.viewSeq = m.viewSeq + 1
    Api(m.top, { method: "GET", path: itemsQuery(m.nextOffset, 200, false), id: "ph-items-" + AsStr(m.viewSeq) })
end sub

' Query for the photo list of what is on screen. all = whole sub-tree (slideshow from an album with sub-folders).
function itemsQuery(offset as Integer, limit as Integer, all as Boolean) as String
    q = "/api/photos/" + m.libId + "/items?order=taken&offset=" + AsStr(offset) + "&limit=" + AsStr(limit)
    if m.mode = "month"
        q = q + "&month=" + UrlEncode(m.month)
    else if m.mode = "albums"
        if not (all and m.albumPath = "")   ' the whole library: no album filter
            q = q + "&album=" + UrlEncode(m.albumPath)
            if all then q = q + "&recursive=1"
        end if
    end if
    return q
end function

sub onHttp()
    resp = m.top.httpResponse
    if resp = invalid then return
    rid = AsStr(resp.id)
    if rid.Left(3) <> "ph-" then return
    BusyOff(m.top)
    kind = rid
    seq = AsStr(m.viewSeq)
    dash = rid.Instr("-")
    dash2 = -1
    if dash >= 0 then dash2 = Right(rid, Len(rid) - dash - 1).Instr("-")
    if dash2 >= 0
        kind = rid.Left(dash + 1 + dash2)
        seq = Right(rid, Len(rid) - dash - dash2 - 2)
    end if
    if kind <> "ph-slide" and seq <> AsStr(m.viewSeq) then return   ' an older view
    if not resp.ok
        if resp.status = 401
            Nav(m.top, { action: "login" })
            return
        end if
        if kind = "ph-slide"
            m.pendingSlide = false
            Toast(m.top, "Could not start the slideshow")
            return
        end if
        m.loadingMore = false
        if resp.status = 404
            Toast(m.top, "This photo library is not available for this account, or the server is older than 2.11.0")
        else
            Toast(m.top, FirstNonEmpty(resp.error, "Could not load photos"))
        end if
        return
    end if
    if kind = "ph-albums"
        m.tiles = PhotoAlbumTiles(resp.json)
        here = 0
        if type(resp.json) = "roAssociativeArray" then here = AsInt(resp.json.here)
        if here > 0
            loadItems(true)
        else
            drawGrid(true)
        end if
    else if kind = "ph-timeline"
        m.tiles = PhotoMonthTiles(resp.json)
        drawGrid(true)
    else if kind = "ph-items"
        m.loadingMore = false
        addItemTiles(resp.json)
        drawGrid(m.nextOffset <= 200)
    else if kind = "ph-slide"
        startSlideshowWith(resp.json)
    else if kind = "ph-more"
        appendViewerItems(resp.json)
    end if
end sub

sub addItemTiles(data as Object)
    if type(data) <> "roAssociativeArray" then return
    items = data.items
    if type(items) <> "roArray" then return
    m.total = AsInt(data.total)
    for each it in items
        t = PhotoItemTile(it)
        m.tiles.Push(t)
        m.hereItems.Push(it)
    end for
    m.nextOffset = m.nextOffset + items.Count()
    if items.Count() = 0 then m.nextOffset = m.total
end sub

sub drawGrid(resetFocus as Boolean)
    content = CreateObject("roSGNode", "ContentNode")
    base = m.global.serverUrl
    tok = m.global.session
    for each t in m.tiles
        n = content.CreateChild("ContentNode")
        n.title = t.name
        SetPosterUrls(n, PhotoImageUrl(base, t.cover, tok))
        clip = t.clip <> invalid and t.clip = true
        dur = ""
        if clip and t.item <> invalid then dur = PhotoDurLabel(t.item.duration)
        n.addFields({ sub1: t.sub1, clip: clip, clipDur: dur })
    end for
    m.grid.content = content
    if content.GetChildCount() = 0
        m.grid.visible = false
        if m.mode = "timeline"
            m.empty.text = "No dated photos yet."
        else
            m.empty.text = "No photos here yet."
        end if
        m.zone = "tabs"
    else
        m.empty.text = ""
        m.grid.visible = true
        if resetFocus and not m.vOpen then m.zone = "grid"
    end if
    if not m.vOpen then focusZone()
end sub

sub onFocused()
    i = m.grid.itemFocused
    if i = invalid or m.loadingMore then return
    if m.nextOffset < m.total and i >= m.tiles.Count() - 10 then loadItems(false)
end sub

sub onSelect()
    i = m.grid.itemSelected
    if i = invalid or i < 0 or i >= m.tiles.Count() then return
    t = m.tiles[i]
    if t.tile = "album"
        m.stack.Push(m.albumPath)
        showAlbums(t.path)
    else if t.tile = "month"
        showMonth(t.month)
    else if t.tile = "photo"
        openViewer(m.hereItems, photoIndexOf(t.item), false, "here")
    end if
end sub

function photoIndexOf(it as Object) as Integer
    for i = 0 to m.hereItems.Count() - 1
        if AsInt(m.hereItems[i].id) = AsInt(it.id) then return i
    end for
    return 0
end function

' Back inside the screen: close the viewer, leave a month, go up a folder. False = let the scene pop the screen.
function photosBack() as Boolean
    if m.vOpen
        closeViewer()
        return true
    end if
    if m.mode = "month"
        showTimeline()
        return true
    end if
    if m.mode = "albums" and m.stack.Count() > 0
        p = m.stack.Pop()
        showAlbums(p)
        return true
    end if
    return false
end function

' ---------------------------------------------------------------- slideshow from the current view
sub startSlideshowHere()
    m.pendingSlide = true
    all = false
    if m.mode = "timeline" then all = true
    if m.mode = "albums"
        for each t in m.tiles
            if t.tile = "album" then all = true
        end for
    end if
    m.slideAll = all
    Busy(m.top, "Starting slideshow...")
    Api(m.top, { method: "GET", path: itemsQuery(0, 1000, all), id: "ph-slide" })
end sub

sub startSlideshowWith(data as Object)
    m.pendingSlide = false
    items = []
    if type(data) = "roAssociativeArray" and type(data.items) = "roArray" then items = data.items
    if items.Count() = 0
        Toast(m.top, "Nothing to show here")
        return
    end if
    m.slideTotal = AsInt(data.total)
    openViewer(items, 0, true, "slide")
end sub

' ---------------------------------------------------------------- viewer
sub openViewer(items as Object, idx as Integer, play as Boolean, track = "" as String)
    if items = invalid or items.Count() = 0 then return
    m.trackTag = track
    m.vTotal = items.Count()
    if track = "here" then m.vTotal = m.total
    if track = "slide" and type(m.slideTotal) = "Integer" then m.vTotal = m.slideTotal
    m.vItems = items
    m.vIdx = idx
    if m.vIdx < 0 or m.vIdx >= items.Count() then m.vIdx = 0
    m.vPlay = play
    m.vOpen = true
    m.viewer.visible = true
    m.viewer.SetFocus(true)
    showCurrent()
end sub

sub closeViewer()
    m.slideTimer.control = "stop"
    stopVideo()
    m.vOpen = false
    m.vPlay = false
    m.viewer.visible = false
    focusZone()
end sub

sub stopVideo()
    m.vLoadTimer.control = "stop"
    if m.vVideo.visible
        m.vVideo.control = "stop"
        m.vVideo.visible = false
    end if
end sub

' The intro video taught us a Video node can sit in "buffering" for ever without an error.
sub onVideoLoadTimeout()
    if not m.vOpen or not m.vVideo.visible then return
    if m.vVideo.state = "playing" or m.vVideo.state = "paused" then return
    closeVideoToPoster()
    m.vState.text = "This clip can't play on this Roku"
    if m.vPlay
        m.slideTimer.duration = 3
        m.slideTimer.control = "start"
    end if
end sub

sub showCurrent()
    m.slideTimer.control = "stop"
    stopVideo()
    it = m.vItems[m.vIdx]
    if it = invalid then return
    m.vShownId = AsInt(it.id)
    base = m.global.serverUrl
    tok = m.global.session
    if AsStr(it.kind) = "clip" and IsNonEmpty(it.clip)
        m.vImage.uri = PhotoImageUrl(base, PhotoTvPath(it), tok)
        c = CreateObject("roSGNode", "ContentNode")
        c.url = PhotoImageUrl(base, AsStr(it.clip), tok)
        c.streamFormat = "mp4"
        c.addField("HttpHeaders", "assocarray", false)
        c.HttpHeaders = { Cookie: "ms_session=" + tok, Authorization: "Bearer " + tok, "X-Movinite-Session": tok, "User-Agent": UserAgent() }
        c.HttpCertificatesFile = "common:/certs/ca-bundle.crt"
        m.vVideo.content = c
        m.vVideo.visible = true
        m.vVideo.control = "play"
        m.vLoadTimer.control = "start"
    else
        m.vImage.uri = PhotoImageUrl(base, PhotoTvPath(it), tok)
    end if
    cnt = AsStr(m.vItems.Count())
    if m.vTotal > m.vItems.Count() then cnt = cnt + "+"
    info = PhotoDateLabel(it.taken_at) + "    " + AsStr(m.vIdx + 1) + " of " + cnt
    a = AsStr(it.album)
    if a <> "" then info = info + "    " + a
    m.vInfo.text = info
    paintState()
end sub

sub paintState()
    if m.vPlay
        m.vState.text = "Slideshow  -  playing"
    else
        m.vState.text = ""
    end if
end sub

sub armSlide()
    m.slideTimer.control = "stop"
    if not m.vPlay or not m.vOpen then return
    it = m.vItems[m.vIdx]
    if it <> invalid and AsStr(it.kind) = "clip" then return   ' clips move on when they end
    m.slideTimer.duration = m.slideSecs
    m.slideTimer.control = "start"
end sub

sub onImageStatus()
    if not m.vOpen then return
    st = m.vImage.loadStatus
    if st = "ready" then armSlide()
    if st = "failed"
        m.vState.text = "This photo isn't available right now"
        if m.vPlay
            m.slideTimer.duration = 2
            m.slideTimer.control = "start"
        end if
    end if
end sub

sub onSlideTick()
    if m.vOpen and m.vPlay then stepViewer(1, true)
end sub

sub onVideoState()
    if not m.vOpen then return
    st = m.vVideo.state
    if st = "playing" then m.vLoadTimer.control = "stop"
    if st = "finished"
        if m.vPlay then stepViewer(1, true) else closeVideoToPoster()
    else if st = "error"
        closeVideoToPoster()
        m.vState.text = "This clip can't play on this Roku"
        if m.vPlay
            m.slideTimer.duration = 3
            m.slideTimer.control = "start"
        end if
    end if
end sub

sub closeVideoToPoster()
    m.vVideo.control = "stop"
    m.vVideo.visible = false
    m.viewer.SetFocus(true)
end sub

sub stepViewer(d as Integer, auto as Boolean)
    n = m.vIdx + d
    if n >= m.vItems.Count() and m.vItems.Count() < m.vTotal and m.trackTag <> ""
        loadMoreForViewer(d, auto)
        return
    end if
    if n >= m.vItems.Count()
        if auto then n = 0 else return
    end if
    if n < 0 then return
    m.vIdx = n
    showCurrent()
end sub

sub loadMoreForViewer(d as Integer, auto as Boolean)
    if m.vLoading then return
    m.vLoading = true
    m.vPendingStep = { d: d, auto: auto }
    q = "/api/photos/" + m.libId + "/items?order=taken&offset=" + AsStr(m.vItems.Count()) + "&limit=300"
    if m.trackTag = "here"
        q = itemsQuery(m.vItems.Count(), 300, false)
    else if m.trackTag = "slide"
        q = itemsQuery(m.vItems.Count(), 300, m.slideAll = true)
    end if
    Api(m.top, { method: "GET", path: q, id: "ph-more" })
end sub

sub appendViewerItems(data as Object)
    m.vLoading = false
    items = []
    if type(data) = "roAssociativeArray" and type(data.items) = "roArray" then items = data.items
    for each it in items
        m.vItems.Push(it)
    end for
    if items.Count() = 0 then m.vTotal = m.vItems.Count()
    st = m.vPendingStep
    m.vPendingStep = invalid
    if st <> invalid and m.vOpen then stepViewer(st.d, st.auto)
end sub

sub togglePlay()
    m.vPlay = not m.vPlay
    paintState()
    if m.vPlay
        if m.vVideo.visible and m.vVideo.state = "paused" then m.vVideo.control = "resume"
        armSlide()
    else
        m.slideTimer.control = "stop"
    end if
end sub

' ---------------------------------------------------------------- keys
function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if m.vOpen
        if key = "back"
            closeViewer()
        else if key = "right" or key = "fastforward"
            stepViewer(1, false)
        else if key = "left" or key = "rewind"
            stepViewer(-1, false)
        else if key = "play" or key = "OK"
            togglePlay()
        end if
        return true
    end if

    if key = "back" then return photosBack()

    if key = "play"
        startSlideshowHere()
        return true
    end if

    if m.zone = "tabs"
        if key = "left"
            if m.tabIdx > 0
                m.tabIdx = m.tabIdx - 1
                paintTabs()
            else
                m.zone = "rail"
                focusZone()
            end if
            return true
        else if key = "right"
            if m.tabIdx < 2 then m.tabIdx = m.tabIdx + 1
            paintTabs()
            return true
        else if key = "down"
            if m.grid.visible
                m.zone = "grid"
                focusZone()
            end if
            return true
        else if key = "OK"
            activateTab()
            return true
        end if
        return false
    end if

    if m.zone = "grid"
        if key = "up"
            f = m.grid.itemFocused
            if f = invalid or f < 5
                m.zone = "tabs"
                focusZone()
                return true
            end if
        else if key = "left"
            f = m.grid.itemFocused
            if f <> invalid and (f mod 5) = 0
                m.zone = "rail"
                focusZone()
                return true
            end if
        end if
        return false
    end if

    if m.zone = "rail" and key = "right"
        if m.grid.visible then m.zone = "grid" else m.zone = "tabs"
        focusZone()
        return true
    end if
    return false
end function
