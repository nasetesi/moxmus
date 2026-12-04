sub init()
    m.rail = m.top.FindNode("rail")
    m.grid = m.top.FindNode("grid")
    m.title = m.top.FindNode("title")
    m.empty = m.top.FindNode("empty")
    m.rail.observeField("selected", "onRail")
    m.grid.observeField("itemSelected", "onSelect")
    m.libRows = m.top.FindNode("libRows")
    m.libRows.observeField("rowItemSelected", "onLibSelect")
    m.libRows.observeField("escapeLeft", "onLibEscape")
    m.libRows.observeField("escapeUp", "onLibEscape")
    m.libGroups = []
    m.mode = "libs"
    m.entries = []
end sub

sub onParams()
    p = m.top.params
    if p <> invalid and p.library <> invalid
        openLib(p.library)
    else
        listLibs()
    end if
end sub

sub onShown()
    onResumed()
end sub

sub onResumed()
    if m.libRows <> invalid and m.libRows.visible
        m.libRows.SetFocus(true)
    else if m.grid.visible
        m.grid.SetFocus(true)
    end if
end sub

sub listLibs()
    m.mode = "libs"
    m.title.text = "Libraries"
    useLibTiles()
    Busy(m.top, "Loading libraries...")
    Api(m.top, { method: "GET", path: "/api/libraries", id: "libs" })
end sub

sub openLib(lib as Object)
    m.mode = "items"
    m.lib = lib
    m.title.text = FirstNonEmpty(lib.name, "Library")
    Busy(m.top, "Loading...")
    Api(m.top, { method: "GET", path: "/api/libraries/" + AsStr(AsInt(lib.id)) + "/items?sort=poster&limit=200", id: "libitems" })
end sub

sub onRail()
    a = m.rail.selected
    if a = "home" then Nav(m.top, { action: "home" })
    if a = "search" then Nav(m.top, { action: "search" })
    if a = "settings" then Nav(m.top, { action: "settings" })
end sub

sub onHttp()
    resp = m.top.httpResponse
    if resp = invalid then return
    BusyOff(m.top)
    if not resp.ok
        if resp.status = 401
            Nav(m.top, { action: "login" })
            return
        end if
        Toast(m.top, FirstNonEmpty(resp.error, "Could not load this library"))
        return
    end if
    if resp.id = "libs" then showLibs(resp.json)
    if resp.id = "libitems" then showItems(resp.json)
    rid = AsStr(resp.id)
    if rid.Left(9) = "libcover-" then applyLibCover(resp)
end sub

sub showLibs(data as Object)
    m.entries = []
    content = CreateObject("roSGNode", "ContentNode")
    arr = data
    if type(data) = "roAssociativeArray"
        if type(data.libraries) = "roArray" then arr = data.libraries
    end if
    if type(arr) <> "roArray"
        m.empty.text = "No libraries yet."
        m.empty.visible = true
        return
    end if
    ' Group by server. Every library carries share{id,name}; fall back to share_id
    ' and finally a single "Libraries" group so nothing is ever dropped.
    order = []
    byKey = {}
    for each lib in arr
        if type(lib) = "roAssociativeArray"
            name = "Libraries"
            key = "none"
            sh = lib.share
            if type(sh) = "roAssociativeArray"
                name = FirstNonEmpty(AsStr(sh.name), "Server " + AsStr(AsInt(sh.id)))
                key = "s" + AsStr(AsInt(sh.id))
            else if lib.share_id <> invalid
                name = "Server " + AsStr(AsInt(lib.share_id))
                key = "s" + AsStr(AsInt(lib.share_id))
            end if
            if byKey[key] = invalid
                byKey[key] = { name: name, libs: [] }
                order.Push(key)
            end if
            byKey[key].libs.Push(lib)
        end if
    end for

    m.libGroups = []
    for each key in order
        g = byKey[key]
        row = content.CreateChild("ContentNode")
        row.title = g.name
        groupLibs = []
        for each lib in g.libs
            n = row.CreateChild("ContentNode")
            n.title = FirstNonEmpty(lib.name, "Library")
            art = FirstNonEmpty(lib.poster, lib.thumb, lib.cover, lib.artwork_poster)
            if art <> "" then SetPosterUrls(n, ThumbUrl(m.global.serverUrl, art, m.global.session))
            n.addFields({
                itemJson: FormatJson(lib),
                itemKind: "library",
                itemId: AsInt(lib.id),
                libKind: AsStr(lib.kind),
                libCountLabel: LibCountLabel(lib)
            })
            groupLibs.Push(lib)
            m.entries.Push(lib)
        end for
        m.libGroups.Push(groupLibs)
    end for

    m.grid.visible = false
    m.libRows.content = content
    if content.GetChildCount() = 0
        m.empty.text = "No libraries yet."
        m.empty.visible = true
        m.libRows.visible = false
    else
        m.empty.text = ""
        m.libRows.visible = true
        m.libRows.SetFocus(true)
    end if
    requestLibCovers()
end sub

sub showItems(data as Object)
    if m.libRows <> invalid then m.libRows.visible = false
    m.entries = []
    content = CreateObject("roSGNode", "ContentNode")
    usePosterTiles()
    items = []
    if type(data) = "roAssociativeArray"
        if type(data.shows) = "roArray"
            for each s in data.shows
                s.kind = "show"
                items.Push(s)
            end for
        end if
        if type(data.items) = "roArray"
            for each it in data.items
                items.Push(it)
            end for
        end if
        if type(data.albums) = "roArray"
            for each a in data.albums
                a.kind = "album"
                items.Push(a)
            end for
        end if
    end if
    for each it in items
        n = content.CreateChild("ContentNode")
        SetPosterUrls(n, ItemPosterUrl(m.global.serverUrl, it, m.global.session, false))
        n.title = ItemTitle(it)
        n.addFields({ progressPct: ProgressPct(it), itemJson: FormatJson(it) })
        m.entries.Push(it)
    end for
    finishGrid(content, "This library is empty.")
end sub

sub finishGrid(content as Object, emptyText as String)
    m.grid.content = content
    if content.GetChildCount() = 0
        m.empty.text = emptyText
        m.grid.visible = false
    else
        m.empty.text = ""
        m.grid.visible = true
        m.grid.SetFocus(true)
    end if
end sub

sub onLibSelect()
    idx = m.libRows.rowItemSelected
    if type(idx) <> "roArray" or idx.Count() < 2 then return
    r = idx[0]
    c = idx[1]
    if r < 0 or r >= m.libGroups.Count() then return
    g = m.libGroups[r]
    if c < 0 or c >= g.Count() then return
    Nav(m.top, { action: "library", library: g[c] })
end sub

sub onLibEscape()
    if m.libRows = invalid then return
    if m.libRows.escapeLeft = true then m.libRows.escapeLeft = false
    if m.libRows.escapeUp = true then m.libRows.escapeUp = false
    if m.rail <> invalid then m.rail.callFunc("focusCurrent")
end sub

sub onSelect()
    i = m.grid.itemSelected
    if i = invalid or i < 0 or i >= m.entries.Count() then return
    it = m.entries[i]
    if m.mode = "libs"
        Nav(m.top, { action: "library", library: it })
        return
    end if
    if AsStr(it.kind) = "show" or (IsNonEmpty(it.show) and AsInt(it.id) = 0 and type(it.episodes) <> invalid)
        Nav(m.top, { action: "show", libraryId: AsInt(FirstNonEmpty(it.library_id, m.lib.id)), show: FirstNonEmpty(it.show, it.title) })
        return
    end if
    if AsStr(it.kind) = "album" then
        Toast(m.top, "Music playback is not in this first Roku version.")
        return
    end if
    Nav(m.top, { action: "details", item: it })
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if key = "right" and m.rail <> invalid and m.rail.IsInFocusChain()
        if m.libRows <> invalid and m.libRows.visible
            m.libRows.SetFocus(true)
        else if m.grid <> invalid and m.grid.visible
            m.grid.SetFocus(true)
        end if
        return true
    else if key = "left"
        ' first column -> rail
        if m.grid <> invalid and m.grid.IsInFocusChain()
            idx = m.grid.itemFocused
            if idx = invalid or (idx mod 8) = 0
                m.rail.callFunc("focusCurrent")
                return true
            end if
        else
            m.rail.callFunc("focusCurrent")
            return true
        end if
    end if
    return false
end function

' These override the XML, so they are the only grid sizes that matter.
' They must match the component's declared size or the tiles overlap (cell too
' small) or gap oddly (cell too large).
sub useLibTiles()
    ' Libraries now render in the grouped HomeRows (libRows), not this grid. Kept in
    ' sync with LibraryItem (362x390) so the grid stays correct if ever reused.
    m.grid.itemComponentName = "LibraryItem"
    m.grid.itemSize = [362, 390]
    m.grid.itemSpacing = [24, 28]
    m.grid.numColumns = 4
    m.grid.numRows = 2
end sub

sub usePosterTiles()
    ' PosterItem is 208x360 (it grew from 192x340 when the home row gained lead
    ' padding). The old [192, 300] cell clipped both edges of every poster.
    ' 7 x 208 + 6 x 14 = 1540, from x=248 -> 1788. Two rows: 2 x 360 + 24 = 744,
    ' from y=130 -> 874.
    m.grid.itemComponentName = "PosterItem"
    m.grid.itemSize = [208, 360]
    m.grid.itemSpacing = [14, 24]
    m.grid.numColumns = 7
    m.grid.numRows = 2
end sub

sub requestLibCovers()
    i = 0
    while i < m.entries.Count()
        lib = m.entries[i]
        lid = AsInt(lib.id)
        if lid <> 0 and not IsPhotoLibrary(lib)   ' 1.0.38: photo libraries have no generic items
            Api(m.top, { method: "GET", path: "/api/libraries/" + AsStr(lid) + "/items?sort=poster&limit=4", id: "libcover-" + AsStr(lid) })
        end if
        i = i + 1
    end while
end sub

sub applyLibCover(resp as Object)
    id = AsStr(resp.id)
    if id.Left(9) <> "libcover-" then return
    lid = AsInt(id.Mid(10))
    if lid = 0 then return
    j = resp.json
    if type(j) <> "roAssociativeArray" then return
    hash = ""
    if type(j.shows) = "roArray"
        for each s in j.shows
            hash = FirstNonEmpty(s.poster, s.show_poster, s.thumb)
            if hash <> "" then exit for
        end for
    end if
    if hash = "" and type(j.items) = "roArray"
        for each it in j.items
            hash = CardPoster(it, false)
            if hash <> "" then exit for
        end for
    end if
    if hash = "" and type(j.albums) = "roArray"
        for each a in j.albums
            hash = FirstNonEmpty(a.poster, a.thumb)
            if hash <> "" then exit for
        end for
    end if
    if hash = "" then return
    url = ThumbUrl(m.global.serverUrl, hash, m.global.session)
    ' Grouped libraries live two levels deep: content -> row -> item.
    content = m.libRows.content
    if content = invalid then content = m.grid.content
    if content = invalid then return
    r = 0
    while r < content.GetChildCount()
        row = content.GetChild(r)
        kids = row
        depth = row.GetChildCount()
        if depth = 0
            if AsInt(row.itemId) = lid
                SetPosterUrls(row, url)
                return
            end if
        else
            c = 0
            while c < depth
                node = kids.GetChild(c)
                if node <> invalid and AsInt(node.itemId) = lid
                    SetPosterUrls(node, url)
                    return
                end if
                c = c + 1
            end while
        end if
        r = r + 1
    end while
end sub

