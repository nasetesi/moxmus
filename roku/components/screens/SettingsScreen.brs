sub init()
    m.rail = m.top.FindNode("rail")
    m.rail.observeField("selected", "onRail")
    m.menu = m.top.FindNode("menu")
    m.labels = ["Sign out", "Change server"]
    m.btns = []
    i = 0
    while i < m.labels.Count()
        g = CreateObject("roSGNode", "Group")
        g.focusable = true
        bg = CreateObject("roSGNode", "Poster")
        bg.id = "bg"
        bg.width = 520
        bg.height = 72
        bg.blendColor = "0x1A1D24FF"
        bg.uri = "pkg:/images/patches/round-8.9.png"
        lb = CreateObject("roSGNode", "Label")
        lb.width = 520
        lb.height = 72
        lb.horizAlign = "center"
        lb.vertAlign = "center"
        lb.font = "font:MediumSystemFont"
        lb.color = "0xFFFFFFFF"
        lb.text = m.labels[i]
        g.AppendChild(bg)
        g.AppendChild(lb)
        m.menu.AppendChild(g)
        m.btns.Push(g)
        i = i + 1
    end while
    g = m.top.GetScene().FindNode("global")
    caps = m.global.caps
    lines = []
    lines.Push("Signed in as " + FirstNonEmpty(m.global.username, "(your account)"))
    lines.Push("Server  " + m.global.serverUrl)
    lines.Push("App  Movinite for Roku " + AppVersion())
    if caps <> invalid
        bits = []
        if caps.hevc then bits.Push("HEVC")
        if caps.hevc10 then bits.Push("Main10")
        if caps.hdr10 then bits.Push("HDR10")
        if caps.hlg then bits.Push("HLG")
        if caps.dv then bits.Push("Dolby Vision")
        if caps.eac3 then bits.Push("E-AC-3")
        if caps.ac3 then bits.Push("AC-3")
        lines.Push("This TV  " + AsStr(caps.disp) + "px  " + JoinBits(bits))
    end if
    lines.Push("Matroska files are remuxed or transcoded; MP4 can Direct Play when this Roku can decode it.")
    m.top.FindNode("info").text = JoinLines(lines)
    if m.btns.Count() > 0 then m.btns[0].SetFocus(true)
    paint()
    m.top.observeField("focusedChild", "paint")
end sub

function JoinBits(bits as Object) as String
    if bits.Count() = 0 then return ""
    s = bits[0]
    i = 1
    while i < bits.Count()
        s = s + " - " + bits[i]
        i = i + 1
    end while
    return s
end function

function JoinLines(lines as Object) as String
    s = lines[0]
    i = 1
    while i < lines.Count()
        s = s + chr(10) + lines[i]
        i = i + 1
    end while
    return s
end function

sub paint()
    for each b in m.btns
        bg = b.FindNode("bg")
        if b.HasFocus() then bg.blendColor = "0xFFFFFFFF" else bg.blendColor = "0x1A1D24FF"
        lb = b.GetChild(1)
        if b.HasFocus() then lb.color = "0x0F1115FF" else lb.color = "0xFFFFFFFF"
    end for
end sub

sub onShown()
    onResumed()
end sub

sub onResumed()
    m.btns[0].SetFocus(true)
end sub

sub onRail()
    a = m.rail.selected
    if a = "home" then Nav(m.top, { action: "home" })
    if a = "search" then Nav(m.top, { action: "search" })
    if a = "libraries" then Nav(m.top, { action: "libraries" })
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if key = "left"
        m.rail.callFunc("focusCurrent")
        return true
    else if key = "up" or key = "down"
        i = 0
        cur = 0
        while i < m.btns.Count()
            if m.btns[i].HasFocus() then cur = i
            i = i + 1
        end while
        if key = "down" and cur < m.btns.Count() - 1 then cur = cur + 1
        if key = "up" and cur > 0 then cur = cur - 1
        m.btns[cur].SetFocus(true)
        return true
    else if key = "OK" or key = "play"
        if m.btns[0].HasFocus()
            Nav(m.top, { action: "signout" })
        else if m.btns.Count() > 1 and m.btns[1].HasFocus()
            Nav(m.top, { action: "setup" })
        end if
        return true
    else if key = "right"
        if m.rail <> invalid and m.rail.IsInFocusChain() and m.btns.Count() > 0
            m.btns[0].SetFocus(true)
            return true
        end if
        return false
    end if
    return false
end function
