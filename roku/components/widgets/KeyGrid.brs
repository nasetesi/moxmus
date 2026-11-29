sub init()
    m.rows = ["ABCDEFGHIJ", "KLMNOPQRST", "UVWXYZ1234", "567890 -'."]
    m.special = ["space", "del", "clear", "search"]
    m.row = 0
    m.col = 0
    m.grid = m.top.FindNode("grid")
    m.preview = m.top.FindNode("preview")
    m.fieldIcon = m.top.FindNode("fieldIcon")
    ApplyFont(m.preview, UiInputFont())
    m.keyNodes = []
    m.top.observeField("focused", "onFocused")
    build()
    highlight()
end sub

sub onFocused()
    highlight()
end sub

sub refreshHighlight()
    highlight()
end sub

sub build()
    m.keyNodes = []
    r = 0
    while r < m.rows.Count()
        rowGroup = CreateObject("roSGNode", "LayoutGroup")
        rowGroup.layoutDirection = "horiz"
        rowGroup.itemSpacings = [6]
        rowKeys = []
        ' Mid() is 0-based here: starting at 1 dropped the first key of every row
        ' (A, K, U, 5 were unreachable) and ran one past the end, adding a blank.
        c = 0
        keys = m.rows[r]
        while c < keys.Len()
            ch = keys.Mid(c, 1)
            rowKeys.Push(makeKey(ch, 56, 56))
            c = c + 1
        end while
        m.keyNodes.Push(rowKeys)
        for each k in rowKeys
            rowGroup.AppendChild(k)
        end for
        m.grid.AppendChild(rowGroup)
        r = r + 1
    end while
    rowGroup = CreateObject("roSGNode", "LayoutGroup")
    rowGroup.layoutDirection = "horiz"
    rowGroup.itemSpacings = [8]
    rowKeys = []
    ' Sized to the 614px letter row above (166+126+126+166 + 3x8 = 608).
    rowKeys.Push(makeKey("space", 166, 56))
    rowKeys.Push(makeKey("del", 126, 56))
    rowKeys.Push(makeKey("clear", 126, 56))
    rowKeys.Push(makeKey("search", 166, 56))
    m.keyNodes.Push(rowKeys)
    for each k in rowKeys
        rowGroup.AppendChild(k)
    end for
    m.grid.AppendChild(rowGroup)
end sub

function makeKey(label as String, w as Integer, h as Integer) as Object
    g = CreateObject("roSGNode", "Group")
    ' Solid rectangle is the reliable focus pill; the 9-patch sits on top.
    fill = CreateObject("roSGNode", "Rectangle")
    fill.id = "fill"
    fill.width = w
    fill.height = h
    fill.color = "0x232833FF"
    bg = CreateObject("roSGNode", "Poster")
    bg.id = "bg"
    bg.width = w
    bg.height = h
    bg.blendColor = "0x232833FF"
    bg.uri = "pkg:/images/patches/round-6.9.png"
    lb = CreateObject("roSGNode", "Label")
    lb.id = "lb"
    lb.width = w
    lb.height = h
    lb.horizAlign = "center"
    lb.vertAlign = "center"
    ApplyFont(lb, UiKeyFont())
    lb.color = "0xE6E9EFFF"
    show = label
    if label = "space" then show = "Space"
    if label = "del" then show = "Delete"
    if label = "clear" then show = "Clear"
    if label = "search" then show = "Search"
    lb.text = show
    g.AppendChild(fill)
    g.AppendChild(bg)
    g.AppendChild(lb)
    g.addFields({ keyLabel: label, fillNode: fill, bgNode: bg, lbNode: lb })
    return g
end function

sub paintKey(k as Object, on as Boolean)
    if k = invalid then return
    fill = k.fillNode
    bg = k.bgNode
    lb = k.lbNode
    if fill = invalid then fill = k.FindNode("fill")
    if bg = invalid then bg = k.FindNode("bg")
    if lb = invalid then lb = k.FindNode("lb")
    if on
        if fill <> invalid then fill.color = "0xFFFFFFFF"
        if bg <> invalid then bg.blendColor = "0xFFFFFFFF"
        if lb <> invalid then lb.color = "0x0F1115FF"
    else
        if fill <> invalid then fill.color = "0x232833FF"
        if bg <> invalid then bg.blendColor = "0x2A2E38FF"
        if lb <> invalid then lb.color = "0xFFFFFFFF"
    end if
end sub

sub highlight()
    r = 0
    while r < m.keyNodes.Count()
        c = 0
        row = m.keyNodes[r]
        while c < row.Count()
            paintKey(row[c], (r = m.row and c = m.col))
            c = c + 1
        end while
        r = r + 1
    end while
    paintPreview(AsStr(m.top.text))
end sub

sub paintPreview(t as String)
    if m.preview = invalid then return
    if t = ""
        m.preview.text = "Search titles"
        m.preview.color = "0x6E7482FF"
        if m.fieldIcon <> invalid then m.fieldIcon.blendColor = "0x6E7482FF"
    else
        m.preview.text = t
        m.preview.color = "0xFFFFFFFF"
        if m.fieldIcon <> invalid then m.fieldIcon.blendColor = "0xB8BCC4FF"
    end if
end sub

sub typeKey(label as String)
    t = m.top.text
    if t = invalid then t = ""
    if label = "del"
        if t.Len() > 0 then t = t.Left(t.Len() - 1)
    else if label = "clear"
        t = ""
    else if label = "space"
        t = t + " "
    else if label = "search"
        m.top.submit = true
        return
    else
        t = t + label
    end if
    m.top.text = t
    paintPreview(t)
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    row = m.keyNodes[m.row]
    if key = "right"
        if m.col < row.Count() - 1
            m.col = m.col + 1
            highlight()
            return true
        end if
        ' At the last key, let Search move focus to the results.
        return false
    else if key = "left"
        if m.col > 0
            m.col = m.col - 1
            highlight()
            return true
        end if
        ' At the first key, let Search move focus to the rail.
        return false
    else if key = "down"
        if m.row < m.keyNodes.Count() - 1
            m.row = m.row + 1
            nxt = m.keyNodes[m.row]
            if m.col > nxt.Count() - 1 then m.col = nxt.Count() - 1
            highlight()
        end if
        return true
    else if key = "up"
        if m.row > 0
            m.row = m.row - 1
            nxt = m.keyNodes[m.row]
            if m.col > nxt.Count() - 1 then m.col = nxt.Count() - 1
            highlight()
            return true
        end if
        return false
    else if key = "OK" or key = "play"
        typeKey(row[m.col].keyLabel)
        highlight()
        return true
    else if key = "backspace" or key = "replay"
        typeKey("del")
        highlight()
        return true
    end if
    return false
end function
