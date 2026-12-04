sub showHint(msg as String)
    if m.hint = invalid then return
    m.hint.text = msg
    m.hint.visible = (msg <> "")
end sub

sub init()
    m.rail = m.top.FindNode("rail")
    m.keys = m.top.FindNode("keys")
    m.grid = m.top.FindNode("grid")
    m.status = m.top.FindNode("status")
    m.hint = m.top.FindNode("hint")
    m.pageTitle = m.top.FindNode("pageTitle")
    ApplyFont(m.pageTitle, UiTitleFont())
    ApplyFont(m.status, UiBodyFont())
    ApplyFont(m.hint, UiBodyFont())
    m.rail.observeField("selected", "onRail")
    m.keys.observeField("text", "onText")
    m.keys.observeField("submit", "onSubmit")
    m.grid.observeField("itemSelected", "onSelect")
    m.timer = createObject("roSGNode", "Timer")
    m.timer.duration = 0.45
    m.timer.repeat = false
    m.timer.observeField("fire", "doSearch")
    m.entries = []
    m.keys.SetFocus(true)
end sub

sub onShown()
    onResumed()
end sub

sub onResumed()
    if m.keys <> invalid
        m.keys.SetFocus(true)
        m.keys.callFunc("refreshHighlight")
    end if
end sub

sub onRail()
    a = m.rail.selected
    if a = "home" then Nav(m.top, { action: "home" })
    if a = "libraries" then Nav(m.top, { action: "libraries" })
    if a = "settings" then Nav(m.top, { action: "settings" })
end sub

sub onText()
    q = m.keys.text
    m.timer.control = "stop"
    if q = invalid or q.Trim() = ""
        m.status.text = ""
        m.grid.visible = false
        showHint("Type a title to search your libraries")
        return
    end if
    m.status.text = "Searching..."
    showHint("")
    m.timer.control = "start"
end sub

sub onSubmit()
    doSearch()
end sub

sub doSearch()
    q = m.keys.text
    if q = invalid or q.Trim() = "" then return
    Api(m.top, { method: "GET", path: "/api/search?q=" + UrlEncode(q.Trim()), id: "search" })
end sub

sub onHttp()
    resp = m.top.httpResponse
    if resp = invalid or resp.id <> "search" then return
    if not resp.ok
        m.status.text = FirstNonEmpty(resp.error, "Search failed")
        showHint("Something went wrong. Try a different title.")
        return
    end if
    data = resp.json
    items = []
    if type(data) = "roAssociativeArray"
        appendAll(items, data.shows, "show")
        appendAll(items, data.items, "")
        appendAll(items, data.episodes, "")
    end if
    m.entries = items
    content = CreateObject("roSGNode", "ContentNode")
    for each it in items
        if AsStr(it.kind) = "" and IsNonEmpty(it.show) and AsInt(it.id) = 0 then it.kind = "show"
        n = content.CreateChild("ContentNode")
        SetPosterUrls(n, ItemPosterUrl(m.global.serverUrl, it, m.global.session, false))
        n.title = ItemTitle(it)
        n.addFields({ progressPct: ProgressPct(it) })
    end for
    m.grid.content = content
    if items.Count() = 0
        m.status.text = "No matches"
        m.grid.visible = false
        showHint("Nothing found. Check the spelling or try fewer words.")
    else
        n = items.Count()
        if n = 1
            m.status.text = "1 result"
        else
            m.status.text = AsStr(n) + " results"
        end if
        ' 1.0.23: server 2.9.0 adds near matches when the exact search finds little
        ' ("Isolated" finds "The Isolate Thief") and says so with closest = true.
        if type(data) = "roAssociativeArray" and data.closest = true
            m.status.text = m.status.text + "  -  includes the closest titles to what you typed"
        end if
        m.grid.visible = true
        showHint("")
    end if
    ' Keep typing: return focus to the keyboard and refresh the key highlight.
    if m.keys <> invalid
        m.keys.SetFocus(true)
        m.keys.callFunc("refreshHighlight")
    end if
end sub

sub appendAll(dest as Object, arr as Object, kind as String)
    if type(arr) <> "roArray" then return
    for each it in arr
        if kind <> "" then it.kind = kind
        dest.Push(it)
    end for
end sub

sub onSelect()
    i = m.grid.itemSelected
    if i = invalid or i < 0 or i >= m.entries.Count() then return
    it = m.entries[i]
    if AsStr(it.kind) = "show"
        Nav(m.top, { action: "show", libraryId: AsInt(it.library_id), show: FirstNonEmpty(it.show, it.title) })
    else
        Nav(m.top, { action: "details", item: it })
    end if
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if key = "right" and m.rail <> invalid and m.rail.IsInFocusChain()
        if m.keys <> invalid then m.keys.SetFocus(true)
        return true
    else if key = "left" and m.grid <> invalid and m.grid.IsInFocusChain()
        m.keys.SetFocus(true)
        return true
    else if key = "right" and m.keys <> invalid and m.keys.IsInFocusChain() and m.grid.visible
        m.grid.SetFocus(true)
        return true
    else if key = "left" and m.keys <> invalid and m.keys.IsInFocusChain()
        m.rail.callFunc("focusCurrent")
        return true
    end if
    return false
end function
