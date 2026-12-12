package net.lumen.media;

import org.json.JSONArray;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
public class VrBookmarksTest {
    @Test public void ordersAndWrapsWithoutSeekingOnSelection() throws Exception {
        VrBookmarks menu=new VrBookmarks();
        menu.load(new JSONArray("[{position:20,title:'B'},{position:1.25,title:'A'},{}]"));
        assertEquals(0,menu.index);
        menu.move(1);
        assertEquals(1250,menu.position());
        assertEquals("A",menu.title());
        menu.move(1);
        assertEquals(20000,menu.position());
        menu.move(1);
        assertEquals(0,menu.index);
        menu.move(-1);
        assertEquals("B",menu.title());
    }
    @Test public void emptyListCanSaveAndBindingsAreVrOnly(){
        VrBookmarks menu=new VrBookmarks();
        menu.load(new JSONArray());
        menu.move(-1);
        assertEquals(0,menu.index);
        ControllerBindings keys=new ControllerBindings();
        keys.put("",22,ControllerBindings.Action.PLAY);
        keys.put("",22,ControllerBindings.Action.VR_MARK);
        assertEquals(ControllerBindings.Action.PLAY,keys.resolve("",22,false));
        assertEquals(ControllerBindings.Action.VR_MARK,keys.resolve("",22,true));
    }
}
