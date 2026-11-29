sub init()
    m.names = ["home", "search", "libraries", "settings"]
    m.idx = 0
    m.top.observeField("focusedChild", "onFocusChange")
    refresh()
end sub

sub onFocusChange()
    refresh()
end sub

sub refresh()
    cur = m.top.current
    i = 0
    while i < m.names.Count()
        n = m.names[i]
        btn = m.top.FindNode("btn-" + n)
        hl = m.top.FindNode("hl-" + n)
        ic = m.top.FindNode("ic-" + n)
        focused = (btn <> invalid and btn.HasFocus())
        if hl <> invalid then hl.visible = focused
        if ic <> invalid
            ' Icons are white-on-transparent PNGs tinted with blendColor.
            ' Poster has no .color field - that is a silent no-op.
            if focused
                ' White pill behind the icon: use the dark background colour for contrast.
                ic.blendColor = "0x0F1115FF"
            else if n = cur
                ic.blendColor = "0xFFFFFFFF"
            else
                ic.blendColor = "0xB8BCC4FF"
            end if
        end if
        i = i + 1
    end while
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if key = "down"
        if m.idx < m.names.Count() - 1
            m.idx = m.idx + 1
            m.top.FindNode("btn-" + m.names[m.idx]).SetFocus(true)
            refresh()
            return true
        end if
        return true
    else if key = "up"
        if m.idx > 0
            m.idx = m.idx - 1
            m.top.FindNode("btn-" + m.names[m.idx]).SetFocus(true)
            refresh()
            return true
        end if
        return true
    else if key = "OK" or key = "play"
        m.top.selected = m.names[m.idx]
        return true
    end if
    ' Right (and any other key) must bubble to the screen so it can move
    ' focus to the hero / rows / grid.
    return false
end function

sub focusCurrent()
    cur = m.top.current
    i = 0
    while i < m.names.Count()
        if m.names[i] = cur then m.idx = i
        i = i + 1
    end while
    btn = m.top.FindNode("btn-" + m.names[m.idx])
    if btn <> invalid then btn.SetFocus(true)
    refresh()
end sub
