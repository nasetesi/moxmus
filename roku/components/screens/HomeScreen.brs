sub init()
    m.rail = m.top.FindNode("rail")
    m.rows = m.top.FindNode("rows")
    m.heroTitle = m.top.FindNode("heroTitle")
    m.heroTitleShadow1 = m.top.FindNode("heroTitleShadow1")
    m.heroTitleShadow2 = m.top.FindNode("heroTitleShadow2")
    m.heroMeta = m.top.FindNode("heroMeta")
    m.heroPlot = m.top.FindNode("heroPlot")
    titleFont = HeroTitleFont()
    factsFont = HeroFactsFont()
    plotFont = HeroPlotFont()
    ApplyFont(m.heroTitle, titleFont)
    ApplyFont(m.heroTitleShadow1, titleFont)
    ApplyFont(m.heroTitleShadow2, titleFont)
    ApplyFont(m.heroMeta, factsFont)
    ApplyFont(m.heroPlot, plotFont)
    m.hero = m.top.FindNode("hero")
    ApplyFont(m.top.FindNode("playLabel"), UiKeyFont())
    m.backdropA = m.top.FindNode("backdropA")
    m.backdropB = m.top.FindNode("backdropB")
    m.bgUrl = ""
    m.bgItemId = 0
    m.bgUseA = true
    m.bgTries = 0
    if m.backdropA <> invalid then m.backdropA.observeField("loadStatus", "onBackdropStatus")
    if m.backdropB <> invalid then m.backdropB.observeField("loadStatus", "onBackdropStatus")
    m.btnPlay = m.top.FindNode("btnPlay")
    ' Hidden AND non-focusable: hiding alone leaves a node that can still hold focus.
    if m.btnPlay <> invalid
        m.btnPlay.visible = false
        m.btnPlay.focusable = false
    end if
    m.playLabel = m.top.FindNode("playLabel")
    m.playBgRect = m.top.FindNode("playBgRect")
    m.playBg = m.top.FindNode("playBg")
    m.empty = m.top.FindNode("empty")
    m.focusTimer = m.top.FindNode("focusTimer")
    m.items = []
    m.focusItem = invalid
    m.focusRow = 0
    m.focusCol = 0
    m.hasHome = false
    m.homeRequested = false
    m.suppressRowFocus = false
    ' "rows", not "play": the hero button is hidden, so the restore watcher must not
    ' try to put focus back on it.
    m.focusTarget = "rows"
    m.focusWatch = m.top.FindNode("focusWatch")
    m.rail.observeField("selected", "onRail")
    m.rows.observeField("rowItemFocused", "onRowFocus")
    ' A plain RowList swallows up/down, so HomeScreen.onKeyEvent never sees them.
    ' HomeRows raises these instead when focus is already at the edge.
    m.rows.observeField("escapeUp", "onRowsEscapeUp")
    m.rows.observeField("escapeLeft", "onRowsEscapeLeft")
    m.rows.observeField("rowItemSelected", "onRowSelect")
    if m.btnPlay <> invalid then m.btnPlay.observeField("focused", "paintPlayFocus")
    if m.focusTimer <> invalid then m.focusTimer.observeField("fire", "onFocusRows")
    if m.focusWatch <> invalid then m.focusWatch.observeField("fire", "onFocusWatch")
    m.top.observeField("focusedChild", "onHomeFocusChange")
    m.top.observeField("visible", "onHomeVisible")
    loadHome(true)
    startFocusWatch()
end sub

sub onParams()
end sub

sub onShown()
    startFocusWatch()
    onResumed()
end sub

sub onResumed()
    startFocusWatch()
    ' Back from details: keep the already-rendered Home. Do not show
    ' "Loading your home..." or rebuild over it. Restore child focus:
    ' goBack() focuses the HomeScreen node itself, so keys would otherwise
    ' have no rail / Play / RowList target and the remote would go dead.
    if m.hasHome = true
        restoreHomeFocus()
        return
    end if
    if m.homeRequested = true then return
    loadHome(true)
end sub

sub onHomeVisible()
    if m.top.visible = true
        startFocusWatch()
        if m.hasHome = true then restoreHomeFocus()
    else
        stopFocusWatch()
    end if
end sub

sub onHomeFocusChange()
    child = "none"
    if m.top.focusedChild <> invalid then child = AsStr(m.top.focusedChild.id)
    FocusLog("home focusedChild=" + child + " has=" + focusWhere())
    ' Log only. Restoring here can steal focus mid-transition.
    ' onResumed, onFocusWatch, and onKeyEvent put it back if it stays lost.
end sub

sub loadHome(showBusy = true as Boolean)
    m.homeRequested = true
    if showBusy then Busy(m.top, "Loading your home...")
    Api(m.top, { method: "GET", path: "/api/home", id: "home" })
end sub

sub onRail()
    a = m.rail.selected
    if a = "search" then Nav(m.top, { action: "search" })
    if a = "libraries" then Nav(m.top, { action: "libraries" })
    if a = "settings" then Nav(m.top, { action: "settings" })
end sub

sub onHttp()
    resp = m.top.httpResponse
    if resp = invalid or resp.id <> "home" then return
    m.homeRequested = false
    BusyOff(m.top)
    if not resp.ok
        ' ready even on failure: the boot overlay is waiting on this field, and a
        ' channel stuck on its own logo is the worst outcome of the lot.
        m.top.ready = true
        if resp.status = 401
            Nav(m.top, { action: "clearsession" })
            Nav(m.top, { action: "login" })
            return
        end if
        Toast(m.top, FirstNonEmpty(resp.error, "Could not load Home"))
        return
    end if
    buildRows(resp.json)
end sub

sub buildRows(data as Object)
    content = CreateObject("roSGNode", "ContentNode")
    m.items = []
    if type(data) <> "roAssociativeArray"
        m.empty.text = "No titles to show yet."
        m.empty.visible = true
        m.top.ready = true
        return
    end if
    addRow(content, "Continue Watching", data.continue, true)
    libs = data.libraries
    if type(libs) = "roArray"
        for each entry in libs
            lib = entry.library
            libName = ""
            if type(lib) = "roAssociativeArray" then libName = FirstNonEmpty(lib.name, "")
            if type(entry.smart_rows) = "roArray"
                for each sr in entry.smart_rows
                    title = FirstNonEmpty(sr.title, sr.key)
                    if libName <> "" and title <> "" then title = title
                    addRow(content, title, sr.items, false)
                end for
            else if type(entry.items) = "roArray"
                kind = ""
                if type(lib) = "roAssociativeArray" then kind = AsStr(lib.kind)
                label = libName
                if kind = "tv" then label = FirstNonEmpty(libName, "TV") + " - Recently added"
                addRow(content, label, entry.items, false)
            end if
            if type(entry.genre_rows) = "roArray"
                for each gr in entry.genre_rows
                    addRow(content, FirstNonEmpty(gr.genre, "Genre"), gr.items, false)
                end for
            end if
        end for
    end if
    ' Ignore RowList focus events fired while content is assigned; they can
    ' point at the next item and show the wrong hero backdrop on first load.
    m.suppressRowFocus = true
    m.rows.content = content
    if content.GetChildCount() = 0
        m.hasHome = false
        m.empty.text = "No titles to show yet. Add a library on the server, then come back."
        m.empty.visible = true
        m.rows.visible = false
        if m.hero <> invalid then m.hero.visible = true
        focusPlay()
        m.suppressRowFocus = false
        ensureHomeFocus()
    else
        m.hasHome = true
        m.empty.visible = false
        m.rows.visible = true
        m.focusRow = 0
        m.focusCol = 0
        updateHero(0, 0)
        ' SetFocus on a RowList can fail in the same tick the content is assigned.
        ' Land on Resume first, then retry the rows so the remote can leave the rail.
        scheduleRowFocus()
    end if
    ' Rows, hero and focus are all set: the boot overlay can reveal this now.
    m.top.ready = true
end sub

sub scheduleRowFocus()
    if m.focusTimer <> invalid
        m.focusTimer.control = "stop"
        m.focusTimer.control = "start"
    else
        onFocusRows()
    end if
end sub

sub onFocusRows()
    if m.rows <> invalid and m.rows.visible and m.rows.content <> invalid and m.rows.content.GetChildCount() > 0
        m.rows.SetFocus(true)
        m.focusTarget = "rows"
        if not m.rows.IsInFocusChain() then focusRail()
        ' Content is on screen; accept focus events and pin the hero to [0,0]
        ' unless the user already moved.
        m.suppressRowFocus = false
        updateHero(0, 0)
    else
        focusRail()
        m.suppressRowFocus = false
    end if
    ensureHomeFocus()
end sub

sub addRow(parent as Object, title as String, items as Object, resume as Boolean)
    if type(items) <> "roArray" or items.Count() = 0 then return
    row = parent.CreateChild("ContentNode")
    row.title = title
    rowItems = []
    for each it in items
        n = row.CreateChild("ContentNode")
        fillPosterNode(n, it, resume)
        rowItems.Push(it)
    end for
    m.items.Push(rowItems)
end sub

sub fillPosterNode(n as Object, it as Object, resume as Boolean)
    url = ItemPosterUrl(m.global.serverUrl, it, m.global.session, false)
    SetPosterUrls(n, url)
    n.title = ItemTitle(it)
    n.description = ItemSubtitle(it, resume)
    n.addFields({
        progressPct: ProgressPct(it),
        itemJson: FormatJson(it),
        itemKind: AsStr(it.kind),
        itemId: AsInt(it.id),
        libraryId: AsInt(it.library_id),
        showName: FirstNonEmpty(it.show, "")
    })
end sub

function itemAt(row as Integer, col as Integer) as Object
    if row < 0 or row >= m.items.Count() then return invalid
    r = m.items[row]
    if col < 0 or col >= r.Count() then return invalid
    return r[col]
end function

' RowList documents rowItemFocused as [row, col].
sub rememberFocus(idx as Object)
    if type(idx) <> "roArray" or idx.Count() < 2 then return
    m.focusRow = idx[0]
    m.focusCol = idx[1]
end sub

sub onRowFocus()
    if m.suppressRowFocus = true then return
    idx = m.rows.rowItemFocused
    if type(idx) <> "roArray" or idx.Count() < 2 then return
    rememberFocus(idx)
    updateHero(m.focusRow, m.focusCol)
end sub

sub updateHero(row as Integer, col as Integer)
    it = itemAt(row, col)
    m.focusItem = it
    m.focusRow = row
    m.focusCol = col
    if it = invalid then return
    if m.hero <> invalid then m.hero.visible = true
    title = ItemTitle(it)
    fitHeroTitle(title)
    m.heroMeta.text = ItemFacts(it)
    m.heroPlot.text = ItemOverview(it)
    layoutHero()
    setHeroBackdrop(HeroBackdropUrl(it), AsInt(it.id))
    if AsFloat(it.position) > 0 and AsFloat(it.duration) > 0
        m.playLabel.text = "Resume"
    else
        m.playLabel.text = "Play"
    end if
    paintPlayFocus()
end sub


' Hero titles wrap onto at most two lines; the sizing ladder lives in
' FitTitleLabels() so the details page cannot drift away from it.
sub fitHeroTitle(title as String)
    ' Two steps, not seven: a title that fits one line keeps the full 119px, and
    ' ANY title that wraps uses 80px. The old ladder gave each title its own size -
    ' the three Hobbit films came out 104 / 104 / 92 and Return of the King 80, so a
    ' shelf of related films looked like four different fonts. 80px holds 50
    ' characters over two lines here, which covers everything short of an outlier.
    m.heroTitleH = FitTitleLabels([m.heroTitle, m.heroTitleShadow1, m.heroTitleShadow2], title, 1240, 2, [119, 80, 70, 60, 52])
end sub

' Everything below the title is FIXED. Only the title moves, growing upward from a
' constant baseline, so Resume/Play, the facts row and the synopsis never shift as you
' move along a row - a one-line title and a two-line title put the button in the same
' place. (It used to flow downward from the title, so the button jumped on every item.)
sub layoutHero()
    METAY = 266          ' facts row - fixed
    GAP = 24             ' space between the title baseline and the facts row
    h = AsInt(m.heroTitleH)
    if h < 40 then h = 125
    if h > METAY - GAP then h = METAY - GAP
    ty = METAY - GAP - h
    if ty < 0 then ty = 0
    if m.heroTitle <> invalid then m.heroTitle.translation = [0, ty]
    if m.heroTitleShadow1 <> invalid then m.heroTitleShadow1.translation = [0, ty + 2]
    if m.heroTitleShadow2 <> invalid then m.heroTitleShadow2.translation = [2, ty + 6]
    if m.heroMeta <> invalid then m.heroMeta.translation = [0, METAY]
    if m.heroPlot <> invalid then m.heroPlot.translation = [0, 320]
    ' 464, not 406: the synopsis is 3 lines from y=320 and ends at 430, so the button
    ' was sitting on its last line. 464 clears it by 34px and still ends 24px above
    ' the rows (hero-local 544).
    if m.btnPlay <> invalid then m.btnPlay.translation = [0, 464]
end sub

sub paintPlayFocus()
    focused = (m.btnPlay <> invalid and m.btnPlay.HasFocus())
    bg = "0xFFFFFFFF"
    if not focused then bg = "0x5B4A9AFF"
    if m.playBg <> invalid then m.playBg.blendColor = bg
    if m.playBgRect <> invalid then m.playBgRect.color = bg
    if m.playLabel <> invalid
        if focused
            m.playLabel.color = "0x0F1115FF"
        else
            m.playLabel.color = "0xFFFFFFFF"
        end if
    end if
end sub

sub onRowSelect()
    idx = m.rows.rowItemSelected
    if type(idx) <> "roArray" or idx.Count() < 2 then return
    openItem(itemAt(idx[0], idx[1]))
end sub

sub openItem(it as Object)
    if it = invalid then return
    ' a show group (library TV view) has show + episodes and may lack a playable id
    if AsStr(it.kind) <> "movie" and AsStr(it.kind) <> "episode" and AsStr(it.kind) <> "video" and IsNonEmpty(it.show) and AsInt(it.id) = 0
        Nav(m.top, { action: "show", libraryId: AsInt(it.library_id), show: it.show })
        return
    end if
    if IsNonEmpty(it.show) and AsStr(it.kind) <> "episode" and AsInt(it.id) = 0
        Nav(m.top, { action: "show", libraryId: AsInt(it.library_id), show: it.show })
        return
    end if
    Nav(m.top, { action: "details", item: it })
end sub

function railFocused() as Boolean
    return m.rail <> invalid and m.rail.IsInFocusChain()
end function

function rowsFocused() as Boolean
    return m.rows <> invalid and m.rows.IsInFocusChain()
end function

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if not homeHasFocus()
        FocusLog("key " + key + " with no child focus; restoring")
        restoreHomeFocus()
    end if
    if key = "right" and railFocused()
        focusPlay()
        return true
    else if key = "down" and m.btnPlay <> invalid and m.btnPlay.HasFocus()
        if m.rows <> invalid and m.rows.visible and m.rows.content <> invalid and m.rows.content.GetChildCount() > 0
            focusRows()
        end if
        paintPlayFocus()
        return true
    else if key = "up" and rowsFocused()
        if m.focusRow = 0
            ' Nothing above the first row any more; stay rather than jump to the rail.
            return true
        end if
        ' Let the RowList move to the previous row.
        return false
    else if key = "left" and m.btnPlay <> invalid and m.btnPlay.HasFocus()
        focusRail()
        return true
    else if key = "left" and rowsFocused()
        ' Use the last onRowFocus column, not a possibly already-advanced
        ' rowItemFocused after the RowList moved from column 1 to 0.
        if m.focusCol = 0
            focusRail()
            return true
        end if
        return false
    else if key = "right" and rowsFocused()
        ' Let the RowList move; if this was the last item it keeps focus.
        return false
    else if (key = "OK" or key = "play") and m.btnPlay <> invalid and m.btnPlay.HasFocus()
        if m.focusItem <> invalid
            Nav(m.top, { action: "player", item: m.focusItem, options: { resume: true } })
        end if
        return true
    end if
    return false
end function

function homeHasFocus() as Boolean
    if m.btnPlay <> invalid and m.btnPlay.HasFocus() then return true
    if rowsFocused() then return true
    if railFocused() then return true
    return false
end function

function focusWhere() as String
    if m.btnPlay <> invalid and m.btnPlay.HasFocus() then return "play"
    if rowsFocused() then return "rows"
    if railFocused() then return "rail"
    if m.top.HasFocus() then return "home"
    return "none"
end function

sub rememberFocusTarget()
    w = focusWhere()
    if w = "play" or w = "rows" or w = "rail" then m.focusTarget = w
end sub

sub onRowsEscapeUp()
    if m.rows = invalid or m.rows.escapeUp <> true then return
    m.rows.escapeUp = false
    focusPlay()
end sub

sub onRowsEscapeLeft()
    if m.rows = invalid or m.rows.escapeLeft <> true then return
    m.rows.escapeLeft = false
    focusRail()
end sub

' The hero Resume/Play button is hidden while browsing - you pick a title and play it
' from its details page. This used to be the default focus target and the landing spot
' when leaving the rows, so rather than chase a dozen call sites it stays the single
' choke point and now sends focus to the rows (or the rail when there are none).
' Nothing may focus a hidden node: that is what locked up the Details screen before.
sub focusPlay()
    if m.rows <> invalid and m.rows.visible and m.rows.content <> invalid and m.rows.content.GetChildCount() > 0
        m.rows.SetFocus(true)
        m.focusTarget = "rows"
        FocusLog("focus rows (hero button hidden)")
        if m.rows.IsInFocusChain() then return
    end if
    focusRail()
end sub

sub focusRows()
    if m.rows <> invalid
        m.rows.SetFocus(true)
        m.focusTarget = "rows"
        FocusLog("focus rows")
        if not m.rows.IsInFocusChain() then focusRail()
    else
        focusRail()
    end if
end sub

sub focusRail()
    if m.rail <> invalid then m.rail.callFunc("focusCurrent")
    m.focusTarget = "rail"
    paintPlayFocus()
    FocusLog("focus rail")
end sub

sub startFocusWatch()
    if m.focusWatch = invalid then return
    m.focusWatch.control = "stop"
    m.focusWatch.control = "start"
end sub

sub stopFocusWatch()
    if m.focusWatch <> invalid then m.focusWatch.control = "stop"
end sub

sub onFocusWatch()
    if m.top.visible <> true then return
    if not homeHasFocus() then restoreHomeFocus()
end sub

sub restoreHomeFocus()
    if m.top.visible <> true then return
    if homeHasFocus()
        rememberFocusTarget()
        return
    end if
    target = m.focusTarget
    FocusLog("restore from " + focusWhere() + " -> " + AsStr(target))
    if target = "rows" and m.rows <> invalid and m.rows.visible and m.rows.content <> invalid and m.rows.content.GetChildCount() > 0
        focusRows()
    else if target = "rail" and m.rail <> invalid
        focusRail()
    else if m.rows <> invalid and m.rows.visible and m.rows.content <> invalid and m.rows.content.GetChildCount() > 0
        focusRows()
    else
        focusPlay()
    end if
    if not homeHasFocus() then focusPlay()
    if not homeHasFocus() and m.rail <> invalid then focusRail()
end sub

sub ensureHomeFocus()
    if m.top.visible <> true then return
    if not homeHasFocus() then restoreHomeFocus()
end sub

sub hideBackdrops()
    if m.backdropA <> invalid
        m.backdropA.visible = false
        m.backdropA.uri = ""
    end if
    if m.backdropB <> invalid
        m.backdropB.visible = false
        m.backdropB.uri = ""
    end if
end sub

sub setHeroBackdrop(url as String, itemId = 0 as Integer)
    if url = invalid then url = ""
    if url = m.bgUrl and itemId = m.bgItemId then return
    m.bgUrl = url
    m.bgItemId = itemId
    m.bgTries = 0
    ' Always drop the previous title's art so a slow or failed load cannot
    ' leave the wrong movie on screen (The Mongoose vs Heart of the Beast).
    hideBackdrops()
    if url = "" then return
    hidden = m.backdropB
    if m.bgUseA = false then hidden = m.backdropA
    if hidden = invalid then return
    hidden.visible = false
    hidden.uri = url
end sub

sub onBackdropStatus(event as Object)
    node = event.getRoSGNode()
    if node = invalid then return
    if AsStr(node.uri) <> m.bgUrl then return
    st = AsStr(node.loadStatus)
    if st = "ready"
        node.visible = true
        other = m.backdropB
        if node.id = "backdropB" then other = m.backdropA
        if other <> invalid then other.visible = false
        m.bgUseA = (node.id = "backdropA")
    else if st = "failed"
        node.visible = false
        failedUrl = m.bgUrl
        node.uri = ""
        if failedUrl <> "" and m.bgTries < 2 and m.bgUrl = failedUrl
            m.bgTries = m.bgTries + 1
            node.uri = failedUrl
            return
        end if
        ' Leave the page dark rather than showing a previous title.
        if m.bgUrl = failedUrl then hideBackdrops()
        m.bgUrl = ""
    end if
    ensureHomeFocus()
end sub
