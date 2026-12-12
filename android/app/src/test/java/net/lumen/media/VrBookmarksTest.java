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

    @Test public void wheelHasStableSelectionNeutralAndPages() throws Exception {
        VrBookmarks menu=new VrBookmarks();
        JSONArray data=new JSONArray();
        for(int i=1;i<=12;i++)data.put(new org.json.JSONObject().put("position",i));
        menu.load(data);
        assertEquals(8,menu.sectors());
        assertTrue(menu.select(2));
        assertEquals(2000,menu.position());
        assertFalse(menu.select(-1));
        assertEquals(2,menu.wheel().selected());
        assertTrue(menu.select(6));
        assertTrue(menu.turnPage());
        assertEquals(6000,menu.position());
        menu.select(6);menu.turnPage();
        assertEquals(11000,menu.position());
        assertEquals(5,menu.sectors());
        menu.select(4);menu.turnPage();
        assertEquals(6000,menu.position());
        menu.wheel().draw(new android.graphics.Canvas(android.graphics.Bitmap.createBitmap(
            768,768,android.graphics.Bitmap.Config.ARGB_8888)));
    }
}
