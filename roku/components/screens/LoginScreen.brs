sub init()
    m.pairGroup = m.top.FindNode("pairGroup")
    m.passGroup = m.top.FindNode("passGroup")
    m.codeLabel = m.top.FindNode("codeLabel")
    m.codeRow = m.top.FindNode("codeRow")
    m.qrFrame = m.top.FindNode("qrFrame")
    m.qrMods = m.top.FindNode("qrMods")
    m.hint = m.top.FindNode("hint")
    m.expireLabel = m.top.FindNode("expireLabel")
    m.pairError = m.top.FindNode("pairError")
    m.passError = m.top.FindNode("passError")
    m.userLabel = m.top.FindNode("userLabel")
    m.passLabel = m.top.FindNode("passLabel")
    m.serverLabel = m.top.FindNode("serverLabel")
    m.mode = "pair"
    m.pollToken = ""
    m.expiresAt = 0
    m.username = ""
    m.password = ""
    m.kb = invalid
    m.kbWhich = ""
    m.poll = createObject("roSGNode", "Timer")
    m.poll.duration = 3
    m.poll.repeat = true
    m.poll.observeField("fire", "onPollFire")
    m.tick = createObject("roSGNode", "Timer")
    m.tick.duration = 1
    m.tick.repeat = true
    m.tick.observeField("fire", "onExpireTick")
    ' Do not assign a Font node. HugeSystemFont and custom Font nodes draw nothing
    ' on some firmware (including the 720p TV this channel was tested on).
    showPairCode("------")
    wireLoginFocus()
    focusPairDefault()
end sub

sub onParams()
    showServerUrl()
    startPair(false)
    focusPairDefault()
end sub

sub onShown()
    if m.mode = "pass" then focusPassDefault() else focusPairDefault()
    paintLoginFocus()
end sub

sub showServerUrl()
    url = ""
    p = m.top.params
    if p <> invalid and IsNonEmpty(p.server) then url = p.server
    if url = "" and m.global <> invalid then url = AsStr(m.global.serverUrl)
    if m.serverLabel <> invalid then m.serverLabel.text = url
end sub

sub showPair()
    m.mode = "pair"
    m.pairGroup.visible = true
    m.passGroup.visible = false
    focusPairDefault()
    startPair(false)
end sub

sub showPass()
    m.mode = "pass"
    m.poll.control = "stop"
    m.tick.control = "stop"
    m.pairGroup.visible = false
    m.passGroup.visible = true
    ' Show the form only. Do not open the keyboard; OK on a field does that.
    focusPassDefault()
end sub

sub focusPairDefault()
    btn = m.top.FindNode("btnPassword")
    if btn <> invalid then btn.SetFocus(true)
    paintLoginFocus()
end sub

sub focusPassDefault()
    btn = m.top.FindNode("btnUser")
    if btn <> invalid then btn.SetFocus(true)
    paintLoginFocus()
end sub

sub startPair(force = false as Boolean)
    m.pairError.text = ""
    m.poll.control = "stop"
    m.tick.control = "stop"
    m.pollToken = ""
    m.expiresAt = 0
    if m.expireLabel <> invalid then m.expireLabel.text = ""
    showPairCode("------")
    hidePairQr()
    body = {}
    if force = true then body = { force: true }
    print "[movinite] pair/start force="; force
    Api(m.top, { method: "POST", path: "/api/pair/start", body: body, id: "pairstart" })
end sub

sub hidePairQr()
    if m.qrFrame <> invalid then m.qrFrame.visible = false
    QrClear(m.qrMods)
    if m.codeRow <> invalid then m.codeRow.translation = [610, 250]
    if m.hint <> invalid then m.hint.text = "Open MOXMUS on a signed-in phone and approve this TV."
end sub

sub showPairQr(url as String)
    if url = "" or m.qrMods = invalid or m.qrFrame = invalid
        hidePairQr()
        return
    end if
    ok = QrPaint(m.qrMods, url, 320)
    if not ok
        hidePairQr()
        return
    end if
    ' FHD: 700px code + 40px gap + 320px QR, centered at x=430.
    if m.codeRow <> invalid then m.codeRow.translation = [430, 250]
    m.qrFrame.translation = [740, 0]
    m.qrFrame.visible = true
    if m.hint <> invalid then m.hint.text = "Scan this code with a signed-in phone, or open MOXMUS and approve this TV."
end sub

sub showPairCode(disp as String)
    if disp = invalid or disp = "" then disp = "------"
    ' Instr is 0-based with -1 for no match, so "= 0" was never true for a code
    ' without a dash and the group separator was never drawn. Mid() is 0-based
    ' too: the second group starts at index 3, not 4.
    if disp.Len() = 6 and disp.Instr("-") < 0
        disp = disp.Left(3) + "-" + disp.Mid(3)
    end if
    if m.codeLabel <> invalid then m.codeLabel.text = disp
end sub

sub onExpireTick()
    if m.mode <> "pair" or m.expiresAt <= 0 then return
    now = CreateObject("roDateTime").AsSeconds()
    remain = m.expiresAt - now
    if remain <= 0
        m.expiresAt = 0
        if m.expireLabel <> invalid then m.expireLabel.text = "Code expired. Getting a new one..."
        startPair(true)
        return
    end if
    mins = remain \ 60
    secs = remain mod 60
    if m.expireLabel <> invalid then m.expireLabel.text = "Expires in " + mins.ToStr() + ":" + Pad2(secs)
end sub

sub onPollFire()
    if m.pollToken = "" then return
    Api(m.top, { method: "POST", path: "/api/pair/poll", body: { token: m.pollToken }, id: "pairpoll" })
end sub

sub signedIn(token as String, username as String)
    m.poll.control = "stop"
    m.tick.control = "stop"
    Nav(m.top, { action: "savesession", token: token, username: username })
    Nav(m.top, { action: "home" })
end sub

function ResponseToken(resp as Object, j as Object) as String
    tok = ""
    if resp <> invalid then tok = AsStr(resp.token)
    if tok <> "" then return tok
    return FirstNonEmpty(AaStr(j, "token"), AaStr(j, "session"), AaStr(j, "ms_session"))
end function

sub onHttp()
    resp = m.top.httpResponse
    if resp = invalid then return
    if resp.id = "pairstart"
        if not resp.ok
            m.pairError.text = FirstNonEmpty(resp.error, "Could not start a sign-in code")
            showPairCode("------")
            hidePairQr()
            return
        end if
        j = resp.json
        if type(j) <> "roAssociativeArray"
            m.pairError.text = "Unexpected reply from the server"
            return
        end if
        disp = FirstNonEmpty(AaStr(j, "display"), AaStr(j, "code"), "------")
        showPairCode(disp)
        m.pollToken = AaStr(j, "poll_token")
        m.expiresAt = 0
        ea = AaStr(j, "expires_at")
        ein = AaStr(j, "expires_in")
        if ea <> ""
            m.expiresAt = Int(Val(ea))
        else if ein <> ""
            m.expiresAt = CreateObject("roDateTime").AsSeconds() + Int(Val(ein))
        end if
        print "[movinite] pair/start display="; disp; " code="; AaStr(j, "code"); " url="; AaStr(j, "url"); " poll_token_len="; AsStr(m.pollToken.Len()); " expires_in="; ein; " expires_at="; ea
        showPairQr(AaStr(j, "url"))
        if m.expiresAt > 0
            onExpireTick()
            m.tick.control = "start"
        end if
        if m.pollToken <> "" and m.mode = "pair" then m.poll.control = "start"
    else if resp.id = "pairpoll"
        if not resp.ok
            if resp.status = 429 then return
            m.pairError.text = FirstNonEmpty(resp.error, "")
            return
        end if
        j = resp.json
        if type(j) <> "roAssociativeArray" then return
        st = AaStr(j, "status")
        tok = ResponseToken(resp, j)
        hasTok = "no"
        if tok <> "" then hasTok = "yes"
        print "[movinite] pair/poll status="; st; " has_token="; hasTok
        if st = "approved" or st = "consumed" or (tok <> "" and st <> "pending" and st <> "expired" and st <> "denied" and st <> "unknown")
            if tok <> ""
                signedIn(tok, AaStr(j, "username"))
                return
            end if
            if st = "approved" or st = "consumed"
                m.poll.control = "stop"
                m.pairError.text = "Approved, but no session was returned. Try a password, or wait for a server update."
                return
            end if
        end if
        if st = "expired" or st = "denied" or st = "unknown"
            m.poll.control = "stop"
            m.pairError.text = "That code expired. Getting a new one..."
            startPair(true)
        end if
    else if resp.id = "login"
        BusyOff(m.top)
        if not resp.ok
            m.passError.text = FirstNonEmpty(resp.error, "Wrong username or password")
            focusPassDefault()
            return
        end if
        j = resp.json
        tok = ResponseToken(resp, j)
        if tok = ""
            m.passError.text = "Signed in, but no session was returned"
            return
        end if
        signedIn(tok, FirstNonEmpty(m.username, AaStr(j, "username")))
    end if
end sub

sub openTextDialog(title as String, current as String, secure as Boolean, which as String)
    d = CreateObject("roSGNode", "KeyboardDialog")
    d.title = title
    d.text = current
    d.buttons = ["OK", "Cancel"]
    if secure
        kb = d.keyboard
        if kb <> invalid
            editBox = kb.textEditBox
            if editBox <> invalid then editBox.secureMode = true
        end if
    end if
    m.kbWhich = which
    m.kb = d
    d.observeField("buttonSelected", "onKbButton")
    d.observeField("wasClosed", "onKbClosed")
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
        if m.kbWhich = "user"
            m.username = t.Trim()
            if m.username = "" then m.userLabel.text = "Username or email" else m.userLabel.text = m.username
        else if m.kbWhich = "pass"
            m.password = t
            if t = "" then m.passLabel.text = "Password" else m.passLabel.text = "********"
        end if
    end if
    which = m.kbWhich
    m.top.GetScene().dialog = invalid
    m.kb = invalid
    ' Return focus to the same field, including when the user presses Back.
    if which = "user"
        m.top.FindNode("btnUser").SetFocus(true)
    else if which = "pass"
        m.top.FindNode("btnPass").SetFocus(true)
    else
        if m.mode = "pass" then focusPassDefault() else focusPairDefault()
    end if
    paintLoginFocus()
end sub

sub doLogin()
    m.passError.text = ""
    if m.username = "" or m.password = ""
        m.passError.text = "Enter your username and password"
        return
    end if
    Busy(m.top, "Signing in...")
    Api(m.top, { method: "POST", path: "/api/login", body: { username: m.username, password: m.password }, id: "login" })
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if key = "back"
        if m.mode = "pass"
            showPair()
            return true
        end if
        ' Stay in the channel on the pair screen.
        return true
    else if key = "OK" or key = "play"
        if m.top.FindNode("btnPassword").HasFocus()
            showPass()
        else if m.top.FindNode("btnNewCode").HasFocus()
            startPair(true)
        else if m.top.FindNode("btnCode").HasFocus()
            showPair()
        else if m.top.FindNode("btnServer").HasFocus()
            Nav(m.top, { action: "setup" })
        else if m.top.FindNode("btnUser").HasFocus()
            openTextDialog("Username or email", m.username, false, "user")
        else if m.top.FindNode("btnPass").HasFocus()
            openTextDialog("Password", "", true, "pass")
        else if m.top.FindNode("btnSignIn").HasFocus()
            doLogin()
        end if
        return true
    else if key = "up" or key = "down" or key = "left" or key = "right"
        return moveLoginFocus(key)
    end if
    return false
end function

function moveLoginFocus(key as String) as Boolean
    order = []
    if m.mode = "pair"
        order = ["btnPassword", "btnNewCode", "btnServer"]
    else
        order = ["btnUser", "btnPass", "btnSignIn", "btnCode", "btnServer"]
    end if
    i = 0
    cur = -1
    while i < order.Count()
        n = m.top.FindNode(order[i])
        if n <> invalid and n.HasFocus() then cur = i
        i = i + 1
    end while
    if cur < 0 then cur = 0
    if key = "down" or key = "right"
        if cur < order.Count() - 1 then cur = cur + 1
    else if key = "up" or key = "left"
        if cur > 0 then cur = cur - 1
    end if
    n = m.top.FindNode(order[cur])
    if n <> invalid then n.SetFocus(true)
    paintLoginFocus()
    return true
end function

sub wireLoginFocus()
    ids = ["btnPassword", "btnNewCode", "btnUser", "btnPass", "btnSignIn", "btnCode", "btnServer"]
    i = 0
    while i < ids.Count()
        n = m.top.FindNode(ids[i])
        if n <> invalid then n.observeField("focused", "paintLoginFocus")
        i = i + 1
    end while
end sub

sub paintLoginFocus()
    paintBtn("btnPassword", "pwBg", "0x2A2E38FF", "0xFFFFFFFF", "pwLabel")
    paintBtn("btnNewCode", "newBg", "0x2A2E38FF", "0xFFFFFFFF", "newLabel")
    paintBtn("btnUser", "userBg", "0x1A1D24FF", "0xFFFFFFFF", "userLabel")
    paintBtn("btnPass", "passBg", "0x1A1D24FF", "0xFFFFFFFF", "passLabel")
    paintBtn("btnSignIn", "signBg", "0x5B4A9AFF", "0xFFFFFFFF", "signLabel")
    paintBtn("btnCode", "codeBg", "0x2A2E38FF", "0xFFFFFFFF", "codeModeLabel")
    paintBtn("btnServer", "srvBg", "0x2A2E38FF", "0xFFFFFFFF", "srvLabel")
end sub

sub paintBtn(btnId as String, bgId as String, idleColor as String, focusColor as String, labelId as String)
    btn = m.top.FindNode(btnId)
    bg = m.top.FindNode(bgId)
    if btn = invalid or bg = invalid then return
    lb = m.top.FindNode(labelId)
    if lb = invalid then lb = FindChildLabel(btn)
    if btn.HasFocus()
        bg.blendColor = focusColor
        if lb <> invalid then lb.color = "0x0F1115FF"
    else
        bg.blendColor = idleColor
        if lb <> invalid then lb.color = "0xFFFFFFFF"
    end if
end sub

function FindChildLabel(node as Object) as Object
    if node = invalid then return invalid
    n = node.GetChildCount()
    i = 0
    while i < n
        c = node.GetChild(i)
        if c <> invalid and c.subtype() = "Label" then return c
        i = i + 1
    end while
    return invalid
end function
