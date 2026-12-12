package net.lumen.media;

import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33)
public class PlaybackHandoffTest {
    private JSONObject state(boolean ok) throws Exception {
        JSONObject ack = new JSONObject().put("id","open").put("ok",ok);
        return new JSONObject().put("last_command",ack).put("file_id",42);
    }

    @Test public void onlyMatchingCommandConfirms() throws Exception {
        assertFalse(PlaybackHandoff.confirmed(new JSONObject(),"open",42));
        assertFalse(PlaybackHandoff.confirmed(state(true),"other",42));
        assertTrue(PlaybackHandoff.confirmed(state(true),"open",42));
    }

    @Test(expected=IllegalStateException.class)
    public void switchedPartAbortsTransfer() throws Exception {
        PlaybackHandoff.confirmed(state(true),"open",43);
    }

    @Test(expected=IllegalStateException.class)
    public void rejectedCommandAbortsTransfer() throws Exception {
        PlaybackHandoff.confirmed(state(false),"open",42);
    }
}
