sub init()
    m.art = m.top.FindNode("art")
    m.ring = m.top.FindNode("ring")
    m.scaleGroup = m.top.FindNode("scaleGroup")
    m.nameLabel = m.top.FindNode("nameLabel")
    m.subLabel = m.top.FindNode("subLabel")
    m.clipBadge = m.top.FindNode("clipBadge")
    m.clipLabel = m.top.FindNode("clipLabel")
end sub

sub onContent()
    c = m.top.itemContent
    if c = invalid then return
    url = ""
    if c.HDPosterUrl <> invalid then url = c.HDPosterUrl
    if url = "" and c.hdposterurl <> invalid then url = c.hdposterurl
    m.art.uri = url
    m.nameLabel.text = AsStr(c.title)
    sub1 = ""
    if c.sub1 <> invalid then sub1 = AsStr(c.sub1)
    m.subLabel.text = sub1
    clip = c.clip <> invalid and c.clip = true
    m.clipBadge.visible = clip
    m.clipLabel.visible = clip
    if clip
        d = ""
        if c.clipDur <> invalid then d = AsStr(c.clipDur)
        if d = "" then m.clipLabel.text = "Clip" else m.clipLabel.text = "Clip " + d
    end if
    applyFocus(m.top.itemHasFocus = true)
end sub

sub onItemFocus()
    applyFocus(m.top.itemHasFocus = true)
end sub

sub onFocusPct()
    applyFocus(m.top.focusPercent <> invalid and m.top.focusPercent > 0.5 and m.top.itemHasFocus = true)
end sub

sub applyFocus(on as Boolean)
    if on
        m.ring.opacity = 1
        m.scaleGroup.scale = [1.05, 1.05]
    else
        m.ring.opacity = 0
        m.scaleGroup.scale = [1, 1]
    end if
end sub
