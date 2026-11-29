sub init()
    m.art = m.top.FindNode("art")
    m.tile = m.top.FindNode("tile")
    m.scrim = m.top.FindNode("scrim")
    m.ringOuter = m.top.FindNode("ringOuter")
    m.scaleGroup = m.top.FindNode("scaleGroup")
    m.kindLabel = m.top.FindNode("kindLabel")
    m.nameLabel = m.top.FindNode("nameLabel")
    m.countLabel = m.top.FindNode("countLabel")
    if m.scaleGroup <> invalid then m.scaleGroup.scaleRotateCenter = [181, 195]
end sub

sub onContent()
    if m.painting = true then return
    m.painting = true
    c = m.top.itemContent
    if c = invalid
        m.painting = false
        return
    end if
    if m.nameLabel <> invalid then m.nameLabel.text = FirstNonEmpty(c.title, "Library")
    kind = ""
    cnt = ""
    if c.libKind <> invalid then kind = AsStr(c.libKind)
    if c.libCountLabel <> invalid then cnt = AsStr(c.libCountLabel)
    if m.kindLabel <> invalid then m.kindLabel.text = LibKindLabel(kind)
    if m.countLabel <> invalid then m.countLabel.text = cnt
    url = ""
    if c.HDPosterUrl <> invalid then url = c.HDPosterUrl
    if url = "" and c.hdposterurl <> invalid then url = c.hdposterurl
    if url <> "" and url.Left(4) <> "pkg:"
        m.art.uri = url
        m.art.visible = true
        if m.scrim <> invalid then m.scrim.color = "0x0F1115E8"
    else
        ' The server has no cover for libraries, and borrowing an item poster does
        ' not always populate. Fall back to bundled per-kind art instead of a flat
        ' colour. A real cover still wins - this only fills the gap.
        m.art.uri = LibFallbackArt(kind)
        m.art.visible = true
        if m.scrim <> invalid then m.scrim.color = "0x0F1115E8"
    end if
    ' Covers can arrive after the node is bound; watch the URL fields.
    if m.boundContent <> invalid
        m.boundContent.unobserveField("HDPosterUrl")
        m.boundContent.unobserveField("hdposterurl")
    end if
    m.boundContent = c
    c.observeField("HDPosterUrl", "onArtUrl")
    c.observeField("hdposterurl", "onArtUrl")
    m.painting = false
end sub

sub onArtUrl()
    if m.painting = true then return
    onContent()
end sub

sub onFocusPct()
    applyFocus(m.top.focusPercent <> invalid and m.top.focusPercent > 0.5)
end sub

sub onItemFocus()
    applyFocus(m.top.itemHasFocus = true)
end sub

sub applyFocus(on as Boolean)
    if on
        if m.ringOuter <> invalid then m.ringOuter.opacity = 1
        if m.scaleGroup <> invalid then m.scaleGroup.scale = [1.06, 1.06]
    else
        if m.top.itemHasFocus = true then return
        if m.top.focusPercent <> invalid and m.top.focusPercent > 0.5 then return
        if m.ringOuter <> invalid then m.ringOuter.opacity = 0
        if m.scaleGroup <> invalid then m.scaleGroup.scale = [1, 1]
    end if
end sub
