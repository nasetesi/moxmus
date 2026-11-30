sub init()
    m.urlLabel = m.top.FindNode("urlLabel")
    m.error = m.top.FindNode("error")
    m.btnEdit = m.top.FindNode("btnEdit")
    m.btnConnect = m.top.FindNode("btnConnect")
    m.editBg = m.top.FindNode("editBg")
    m.connectBg = m.top.FindNode("connectBg")
    m.focus = 1
    m.url = DefaultServer()
    m.urlLabel.text = m.url
    m.btnConnect.SetFocus(true)
    paintFocus()
    m.top.observeField("focusedChild", "paintFocus")
end sub

sub onParams()
    p = m.top.params
    if p <> invalid and IsNonEmpty(p.url)
        m.url = p.url
        m.urlLabel.text = m.url
    end if
    m.btnConnect.SetFocus(true)
    paintFocus()
end sub

sub onShown()
    if not m.btnEdit.HasFocus() and not m.btnConnect.HasFocus()
        m.btnConnect.SetFocus(true)
    end if
    paintFocus()
end sub

sub paintFocus()
    if m.btnEdit.HasFocus()
        m.editBg.blendColor = "0xFFFFFFFF"
        m.connectBg.blendColor = "0x5B4A9AFF"
        m.btnEdit.GetChild(1).color = "0x0F1115FF"
        m.btnConnect.GetChild(1).color = "0xFFFFFFFF"
    else if m.btnConnect.HasFocus()
        m.editBg.blendColor = "0x2A2E38FF"
        m.connectBg.blendColor = "0xFFFFFFFF"
        m.btnEdit.GetChild(1).color = "0xFFFFFFFF"
        m.btnConnect.GetChild(1).color = "0x0F1115FF"
    else
        m.editBg.blendColor = "0x2A2E38FF"
        m.connectBg.blendColor = "0x5B4A9AFF"
        m.btnEdit.GetChild(1).color = "0xFFFFFFFF"
        m.btnConnect.GetChild(1).color = "0xFFFFFFFF"
    end if
end sub

sub openKeyboard()
    d = CreateObject("roSGNode", "KeyboardDialog")
    d.title = "Server address"
    d.text = m.url
    d.buttons = ["OK", "Cancel"]
    d.observeField("buttonSelected", "onKbButton")
    d.observeField("wasClosed", "onKbClosed")
    m.kb = d
    m.top.GetScene().dialog = d
end sub

sub onKbButton()
    if m.kb = invalid then return
    closeKeyboard(m.kb.buttonSelected = 0)
end sub

sub onKbClosed()
    if m.kb = invalid then return
    closeKeyboard(false)
end sub

sub closeKeyboard(accept as Boolean)
    if m.kb = invalid then return
    if accept
        t = m.kb.text
        if IsNonEmpty(t)
            m.url = t.Trim()
            m.urlLabel.text = m.url
        end if
    end if
    m.top.GetScene().dialog = invalid
    m.kb = invalid
    m.btnEdit.SetFocus(true)
    paintFocus()
end sub

sub connect()
    u = m.url.Trim()
    if u = "" then u = DefaultServer()
    if u.Left(4) <> "http" then u = "https://" + u
    while u.Right(1) = "/"
        u = u.Left(u.Len() - 1)
    end while
    m.url = u
    m.urlLabel.text = u
    m.error.text = ""
    Busy(m.top, "Connecting...")
    Api(m.top, { method: "GET", path: u + "/api/health", id: "health" })
end sub

sub onHttp()
    resp = m.top.httpResponse
    if resp = invalid or resp.id <> "health" then return
    BusyOff(m.top)
    if not resp.ok
        m.error.text = FirstNonEmpty(resp.error, "Could not reach that server")
        return
    end if
    Nav(m.top, { action: "login", server: m.url })
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if key = "back"
        return true
    else if key = "left" or key = "right" or key = "up" or key = "down"
        if m.btnEdit.HasFocus() then m.btnConnect.SetFocus(true) else m.btnEdit.SetFocus(true)
        paintFocus()
        return true
    else if key = "OK" or key = "play"
        if m.btnEdit.HasFocus()
            openKeyboard()
        else
            connect()
        end if
        return true
    end if
    return false
end function
