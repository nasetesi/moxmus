' Keys the player screen implements itself. Everything here is swallowed so the
' base Video node's built-in transport handling never sees it.
function OwnedKeys() as Object
    return {
        up: true, down: true, left: true, right: true,
        OK: true, play: true, pause: true, replay: true,
        fastforward: true, rewind: true
    }
end function

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if key = "options" or key = "info"
        m.top.captionsKey = true
        return true
    end if
    if OwnedKeys().DoesExist(key)
        m.top.screenKey = key
        return true
    end if
    ' "back" and anything else stays the platform's business.
    return false
end function
