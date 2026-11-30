package org.movinite.app;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import static org.junit.Assert.*;

/** 2.9.7: the Subtitles sheet lists English tracks only. */
public class EnglishTracksTest {
    private static JSONObject t(String key, String label, String lang) throws Exception {
        JSONObject o = new JSONObject().put("key", key).put("label", label).put("kind", "text");
        o.put("lang", lang == null ? JSONObject.NULL : lang);
        return o;
    }

    @Test public void languageCodeDecidesWhenThereIsOne() throws Exception {
        assertTrue(CaptionSwitch.isEnglish(t("s2", "en", "en")));
        assertTrue(CaptionSwitch.isEnglish(t("s3", "SDH", "eng")));
        assertTrue(CaptionSwitch.isEnglish(t("s4", "Forced", "en-US")));
        assertFalse(CaptionSwitch.isEnglish(t("s5", "Spanish", "spa")));
        assertFalse("the label must not override a real code", CaptionSwitch.isEnglish(t("s6", "English dub notes", "fre")));
        assertFalse(CaptionSwitch.isEnglish(null));
    }

    @Test public void labelDecidesWhenThereIsNoCode() throws Exception {
        assertTrue(CaptionSwitch.isEnglish(t("s2", "English (SDH)", null)));
        assertTrue(CaptionSwitch.isEnglish(t("e0", "Movie.2015.en", null)));
        assertTrue(CaptionSwitch.isEnglish(t("e1", "ENG", null)));
        assertFalse(CaptionSwitch.isEnglish(t("e2", "Bengali", null)));
        assertFalse(CaptionSwitch.isEnglish(t("e3", "French", null)));
        assertFalse(CaptionSwitch.isEnglish(t("s9", "Track 9", null)));
        assertTrue("an unnamed sidecar file stays", CaptionSwitch.isEnglish(t("e0", "External", null)));
    }

    @Test public void sheetListsEnglishPlusTheTrackThatIsOn() throws Exception {
        JSONArray subs = new JSONArray()
            .put(t("s2", "English", "eng")).put(t("s3", "Español", "spa"))
            .put(t("s4", "English SDH", "eng")).put(t("s5", "Deutsch", "ger"));
        assertEquals(java.util.Arrays.asList(0, 2), CaptionSwitch.menuTracks(subs, ""));
        assertEquals(java.util.Arrays.asList(0, 1, 2), CaptionSwitch.menuTracks(subs, "s3"));
    }

    @Test public void noEnglishTrackListsEverything() throws Exception {
        JSONArray subs = new JSONArray().put(t("s2", "Español", "spa")).put(t("s3", "Deutsch", "ger"));
        assertEquals(java.util.Arrays.asList(0, 1), CaptionSwitch.menuTracks(subs, ""));
        assertTrue(CaptionSwitch.menuTracks(null, "").isEmpty());
    }
}
