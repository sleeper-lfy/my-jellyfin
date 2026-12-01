package net.lumen.media;

import android.app.AlertDialog;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.widget.AutoCompleteTextView;
import android.widget.ArrayAdapter;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.ScrollView;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.android.controller.ActivityController;
import okhttp3.mockwebserver.MockWebServer;
import okhttp3.mockwebserver.MockResponse;
import okhttp3.mockwebserver.Dispatcher;
import okhttp3.mockwebserver.RecordedRequest;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.List;
import static org.junit.Assert.*;
import static org.robolectric.Shadows.shadowOf;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33)
public class BrowseUiTest {
    private void call(Object object,String name)throws Exception{Method method=object.getClass().getDeclaredMethod(name);method.setAccessible(true);method.invoke(object);}
    private void field(Object object,String name,Object value)throws Exception{Field field=object.getClass().getDeclaredField(name);field.setAccessible(true);field.set(object,value);}
    private void connect(MainActivity activity,MockWebServer server)throws Exception{field(activity,"api",new Api(new Connection(server.url("/").toString(),"abcdefghijklmnopqrstuvwxyz123456")));field(activity,"utilityPage","");}
    private com.google.android.material.tabs.TabLayout tabs(View root){if(root instanceof com.google.android.material.tabs.TabLayout)return (com.google.android.material.tabs.TabLayout)root;if(root instanceof ViewGroup)for(int i=0;i<((ViewGroup)root).getChildCount();i++){com.google.android.material.tabs.TabLayout found=tabs(((ViewGroup)root).getChildAt(i));if(found!=null)return found;}return null;}
    private List<AutoCompleteTextView> inputs(View view){
        List<AutoCompleteTextView> result=new ArrayList<>();
        if(view instanceof AutoCompleteTextView)result.add((AutoCompleteTextView)view);
        if(view instanceof ViewGroup)for(int i=0;i<((ViewGroup)view).getChildCount();i++)result.addAll(inputs(((ViewGroup)view).getChildAt(i)));
        return result;
    }
    @Test public void connectionOffersEditableDiscoveredServerDropdownInsideScroll()throws Exception{
        try(ActivityController<MainActivity> lifecycle=Robolectric.buildActivity(MainActivity.class).create()){
            MainActivity activity=lifecycle.get();View content=activity.findViewById(android.R.id.content);
            List<AutoCompleteTextView> fields=inputs(content);
            assertEquals(1,fields.size());AutoCompleteTextView address=fields.get(0);
            assertNotNull(address.getAdapter());assertTrue(address.enoughToFilter());
            @SuppressWarnings("unchecked") ArrayAdapter<ServerDiscovery.Server> servers=(ArrayAdapter<ServerDiscovery.Server>)address.getAdapter();
            servers.add(new ServerDiscovery.Server("http://192.168.1.30:18097","Media PC"));
            address.getOnItemClickListener().onItemClick(null,null,0,0);
            assertEquals("http://192.168.1.30:18097",address.getText().toString());
            address.setText("http://192.168.1.55:8097",false);
            assertEquals("http://192.168.1.55:8097",address.getText().toString());
            View parent=address;
            while(parent.getParent() instanceof View&&!(parent instanceof ScrollView))parent=(View)parent.getParent();
            assertTrue("Connect fields must remain reachable on small displays",parent instanceof ScrollView);
        }
    }
    @Test public void tagActorAndYearDropdownsUseAuthenticatedFullLibraryFacetsAndApplyTogether()throws Exception{
        try(MockWebServer server=new MockWebServer();ActivityController<MainActivity> lifecycle=Robolectric.buildActivity(MainActivity.class).create()){
            server.setDispatcher(new Dispatcher(){@Override public MockResponse dispatch(RecordedRequest request){
                assertEquals("Bearer abcdefghijklmnopqrstuvwxyz123456",request.getHeader("Authorization"));
                return new MockResponse().setHeader("Content-Type","application/json").setBody(request.getPath().startsWith("/api/filters")
                    ?"{\"tags\":[\"Drama\",\"Travel\"],\"actors\":[\"Example actor\"],\"years\":[2024,2020]}"
                    :"{\"items\":[],\"total\":0}");
            }});server.start();MainActivity activity=lifecycle.get();
            connect(activity,server);
            call(activity,"showLibrary");call(activity,"showFilters");
            LibraryFilterBottomSheet dialog=(LibraryFilterBottomSheet)org.robolectric.shadows.ShadowDialog.getLatestDialog();
            List<AutoCompleteTextView> fields=inputs(dialog.getWindow().getDecorView());assertEquals(8,fields.size());
            long deadline=System.currentTimeMillis()+6000;
            while(fields.get(0).getAdapter()==null&&System.currentTimeMillis()<deadline){Thread.sleep(20);shadowOf(Looper.getMainLooper()).idle();}
            assertNotNull(fields.get(0).getAdapter());assertEquals(2,fields.get(0).getAdapter().getCount());
            assertEquals("Example actor",fields.get(1).getAdapter().getItem(0));
            assertEquals("2024",fields.get(3).getAdapter().getItem(0));
            fields.get(0).setText("Drama",false);fields.get(1).setText("Example actor",false);((AutoCompleteTextView)dialog.getWindow().getDecorView().findViewWithTag("filterYearTo")).setText("2024",false);
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).performClick();assertFalse(dialog.isShowing());
            Method path=MainActivity.class.getDeclaredMethod("listPath");path.setAccessible(true);String query=(String)path.invoke(activity);
            assertTrue("tag",query.contains("tag=Drama"));assertTrue("actor",query.contains("actor=Example%20actor"));assertTrue("yearmax",query.contains("year_max=2024"));
            call(activity,"showFilters");LibraryFilterBottomSheet second=(LibraryFilterBottomSheet)org.robolectric.shadows.ShadowDialog.getLatestDialog();
            List<AutoCompleteTextView> secondFields=inputs(second.getWindow().getDecorView());
            AutoCompleteTextView to=second.getWindow().getDecorView().findViewWithTag("filterYearTo");to.setText("bad",false);second.getButton(AlertDialog.BUTTON_POSITIVE).performClick();
            assertTrue(second.isShowing());assertNotNull(to.getError());
            LibraryFilterBottomSheet clear=second;clear.getButton(AlertDialog.BUTTON_NEUTRAL).performClick();clear.getButton(AlertDialog.BUTTON_POSITIVE).performClick();shadowOf(Looper.getMainLooper()).idle();
            String cleared=(String)path.invoke(activity);assertTrue("cleared="+cleared,cleared.contains("&tag=&actor=&"));
        }
    }
    private View findText(View view,String wanted){
        if(view instanceof android.widget.TextView&&((android.widget.TextView)view).getText().toString().equals(wanted))return view;
        if(view instanceof ViewGroup)for(int i=0;i<((ViewGroup)view).getChildCount();i++){
            View found=findText(((ViewGroup)view).getChildAt(i),wanted);if(found!=null)return found;
        }
        return null;
    }
    private android.widget.EditText searchInput(View view){
        if(view instanceof android.widget.EditText)return (android.widget.EditText)view;
        if(view instanceof ViewGroup)for(int i=0;i<((ViewGroup)view).getChildCount();i++){
            android.widget.EditText found=searchInput(((ViewGroup)view).getChildAt(i));if(found!=null)return found;
        }
        return null;
    }
    @Test public void downloadClickUsesServerQueueAndSavedDirectoryInsteadOfDownloadingOnPhone()throws Exception{
        java.util.concurrent.atomic.AtomicReference<RecordedRequest> submitted=new java.util.concurrent.atomic.AtomicReference<>();
        try(MockWebServer server=new MockWebServer();ActivityController<MainActivity> lifecycle=Robolectric.buildActivity(MainActivity.class).create()){
            server.setDispatcher(new Dispatcher(){@Override public MockResponse dispatch(RecordedRequest request){
                assertEquals("Bearer abcdefghijklmnopqrstuvwxyz123456",request.getHeader("Authorization"));
                if(request.getMethod().equals("POST")&&request.getPath().equals("/api/works/42/downloads")){
                    submitted.set(request);return new MockResponse().setResponseCode(202).setBody("{\"task_id\":\"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\"}");
                }
                return new MockResponse().setBody("{\"status\":\"running\",\"payload\":{\"message\":\"Downloading on server\"}}");
            }});server.start();MainActivity activity=lifecycle.get();
            connect(activity,server);
            org.json.JSONObject work=new org.json.JSONObject("{\"id\":42,\"title\":\"Chosen movie\",\"kind\":\"movie\",\"year\":2024,\"file_count\":0,\"files\":[],\"download_directory\":\"D:/Media/Movies/Chosen movie\",\"download_url\":[{\"url\":\"https://example.org/video.mp4\",\"method\":\"direct\",\"description\":\"Download sample\"}]}");
            Method render=MainActivity.class.getDeclaredMethod("renderDetail",org.json.JSONObject.class);render.setAccessible(true);render.invoke(activity,work);
            View root=activity.findViewById(android.R.id.content);
            assertNotNull(findText(root,"保存到电脑：D:/Media/Movies/Chosen movie"));
            View download=findText(root,"Download sample");assertNotNull(download);download.performClick();
            long deadline=System.currentTimeMillis()+6000;
            while(activity.getSharedPreferences("download-tasks",0).getString("42","").isEmpty()&&System.currentTimeMillis()<deadline){Thread.sleep(20);shadowOf(Looper.getMainLooper()).idle();}
            assertNotNull(submitted.get());assertEquals("{\"index\":0}",submitted.get().getBody().readUtf8());
            assertEquals("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",activity.getSharedPreferences("download-tasks",0).getString("42",""));
        }
    }

    @Test public void sortingPersistsAndReturningFromDetailKeepsLibraryView()throws Exception{
        try(MockWebServer server=new MockWebServer();ActivityController<MainActivity> lifecycle=Robolectric.buildActivity(MainActivity.class).create()){
            server.setDispatcher(new Dispatcher(){@Override public MockResponse dispatch(RecordedRequest request){return new MockResponse().setHeader("Content-Type","application/json").setBody("{\"items\":[],\"total\":0}");}});server.start();
            MainActivity activity=lifecycle.get();connect(activity,server);
            call(activity,"showLibrary");call(activity,"sorting");AlertDialog menu=org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog();
            menu.getListView().performItemClick(menu.getListView().getChildAt(1),1,1);
            Method path=MainActivity.class.getDeclaredMethod("listPath");path.setAccessible(true);assertTrue(((String)path.invoke(activity)).contains("sort=title"));
            assertEquals("title",activity.getSharedPreferences("catalog",0).getString("sort",""));
            Field root=MainActivity.class.getDeclaredField("root");root.setAccessible(true);Object original=root.get(activity);field(activity,"browseRoot",original);field(activity,"offset",60);
            Field recordsField=MainActivity.class.getDeclaredField("browseRecords");recordsField.setAccessible(true);
            @SuppressWarnings("unchecked") java.util.Map<Long,org.json.JSONObject> records=(java.util.Map<Long,org.json.JSONObject>)recordsField.get(activity);
            org.json.JSONObject record=new org.json.JSONObject().put("id",42).put("favorite",0);records.put(42L,record);
            org.json.JSONObject work=new org.json.JSONObject("{\"id\":42,\"title\":\"Seasons\",\"kind\":\"series\",\"files\":[{\"id\":1,\"name\":\"Episode 1\",\"season\":1,\"episode\":1},{\"id\":2,\"name\":\"Episode 2\",\"season\":2,\"episode\":1}]}");
            Method render=MainActivity.class.getDeclaredMethod("renderDetail",org.json.JSONObject.class);render.setAccessible(true);render.invoke(activity,work);
            assertNotNull(findText(activity.findViewById(android.R.id.content),"季与集"));
            work.put("favorite",1);
            activity.onBackPressed();assertEquals(1,record.optInt("favorite"));assertSame(original,root.get(activity));Field offset=MainActivity.class.getDeclaredField("offset");offset.setAccessible(true);assertEquals(60,offset.getInt(activity));
        }
    }

    @Test public void metadataBackRestoresOriginDetailAndTopLevelDiscoveryUsesDiscoveryApi()throws Exception{
        try(MockWebServer server=new MockWebServer();ActivityController<MainActivity> lifecycle=Robolectric.buildActivity(MainActivity.class).create()){
            server.setDispatcher(new Dispatcher(){@Override public MockResponse dispatch(RecordedRequest request){
                assertEquals("Bearer abcdefghijklmnopqrstuvwxyz123456",request.getHeader("Authorization"));
                return new MockResponse().setHeader("Content-Type","application/json").setBody("{\"items\":[],\"total\":0}");
            }});server.start();MainActivity activity=lifecycle.get();
            connect(activity,server);
            field(activity,"kind","series");field(activity,"query","Original search");call(activity,"showLibrary");
            org.json.JSONObject work=new org.json.JSONObject("{\"id\":42,\"title\":\"Source detail\",\"kind\":\"series\",\"files\":[],\"tags\":[\"Adventure\"],\"actors\":[{\"name\":\"Example actor\"}]}");
            Method render=MainActivity.class.getDeclaredMethod("renderDetail",org.json.JSONObject.class);render.setAccessible(true);render.invoke(activity,work);
            View tag=findText(activity.findViewById(android.R.id.content),"Adventure");assertNotNull(tag);tag.performClick();
            Method path=MainActivity.class.getDeclaredMethod("listPath");path.setAccessible(true);
            assertTrue(((String)path.invoke(activity)).contains("tag=Adventure"));
            render.invoke(activity,work);
            View actor=findText(activity.findViewById(android.R.id.content),"Example actor");assertNotNull(actor);assertTrue(((View)actor.getParent()).performClick());
            assertTrue(((String)path.invoke(activity)).contains("actor=Example%20actor"));
            activity.onBackPressed();
            Field selected=MainActivity.class.getDeclaredField("detailId");selected.setAccessible(true);assertEquals(42,selected.getLong(activity));
            assertTrue(((String)path.invoke(activity)).contains("tag=Adventure"));
            activity.onBackPressed();assertEquals(0,selected.getLong(activity));
            activity.onBackPressed();assertEquals(42,selected.getLong(activity));
            String restored=(String)path.invoke(activity);assertTrue(restored.contains("kind=series"));assertTrue(restored.contains("q=Original%20search"));
            activity.onBackPressed();
            View discovery=activity.findViewById(android.R.id.content).findViewWithTag("nav:discover");assertNotNull(discovery);discovery.performClick();
            assertTrue(((String)path.invoke(activity)).startsWith("/api/discover?"));
            activity.discoveryCoordinator.onNavigatePrimary("home");com.google.android.material.tabs.TabLayout feed=tabs(activity.findViewById(android.R.id.content));assertNotNull(feed);assertEquals("推荐",feed.getTabAt(0).getText().toString());feed.getTabAt(0).select();
            assertTrue(((String)path.invoke(activity)).startsWith("/api/recommendations?"));
        }
    }

    @Test public void immediateBackDuringHistoryPageRestoreReissuesCancelledLibraryRead()throws Exception{
        java.util.concurrent.atomic.AtomicInteger discoveryReads=new java.util.concurrent.atomic.AtomicInteger();
        try(MockWebServer server=new MockWebServer();ActivityController<MainActivity> lifecycle=Robolectric.buildActivity(MainActivity.class).create()){
            server.setDispatcher(new Dispatcher(){@Override public MockResponse dispatch(RecordedRequest request){
                if(request.getPath().startsWith("/api/discover?"))discoveryReads.incrementAndGet();
                return new MockResponse().setHeader("Content-Type","application/json")
                    .setBody("{\"items\":[{\"id\":42,\"title\":\"Restored movie\",\"kind\":\"movie\",\"favorite\":0}],\"total\":1}")
                    .setBodyDelay(300,java.util.concurrent.TimeUnit.MILLISECONDS);
            }});server.start();MainActivity activity=lifecycle.get();
            connect(activity,server);
            field(activity,"discovery",true);call(activity,"showLibrary");
            org.json.JSONObject work=new org.json.JSONObject("{\"id\":42,\"title\":\"Restored movie\",\"kind\":\"movie\",\"files\":[],\"tags\":[\"Remote tag\"]}");
            Method render=MainActivity.class.getDeclaredMethod("renderDetail",org.json.JSONObject.class);render.setAccessible(true);render.invoke(activity,work);
            findText(activity.findViewById(android.R.id.content),"Remote tag").performClick();
            Method path=MainActivity.class.getDeclaredMethod("listPath");path.setAccessible(true);
            assertTrue(((String)path.invoke(activity)).startsWith("/api/discover?"));
            assertTrue(((String)path.invoke(activity)).contains("tag_q=Remote%20tag"));
            activity.onBackPressed();activity.onBackPressed();
            long deadline=System.currentTimeMillis()+6000;
            DiscoveryCoordinator restored=activity.discoveryCoordinator;
            while((restored.snapshot().loading||restored.snapshot().items.stream().noneMatch(item->item.id==42))&&System.currentTimeMillis()<deadline){Thread.sleep(20);shadowOf(Looper.getMainLooper()).idle();}
            assertSame("return must resume the same saved discovery host",restored,activity.discoveryCoordinator);
            assertTrue("Restored list must finish after immediately returning from its detail",restored.snapshot().items.stream().anyMatch(item->item.id==42));
            assertFalse("cancelled generation must not leave the coordinator loading",restored.snapshot().loading);
            assertTrue("history restoration must perform a fresh discover read",discoveryReads.get()>=2);
            assertTrue(((String)path.invoke(activity)).startsWith("/api/discover?"));
        }
    }

    @Test public void recommendationSearchKeepsRecommendationContext()throws Exception{
        try(MockWebServer server=new MockWebServer();ActivityController<MainActivity> lifecycle=Robolectric.buildActivity(MainActivity.class).create()){
            server.setDispatcher(new Dispatcher(){@Override public MockResponse dispatch(RecordedRequest request){return new MockResponse().setHeader("Content-Type","application/json").setBody("{\"items\":[],\"total\":0}");}});
            server.start();MainActivity activity=lifecycle.get();connect(activity,server);
            field(activity,"recommended",true);call(activity,"showLibrary");
            android.widget.EditText search=searchInput(activity.findViewById(android.R.id.content));assertNotNull(search);search.setText("Search title");
            search.onEditorAction(android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH);
            Method path=MainActivity.class.getDeclaredMethod("listPath");path.setAccessible(true);String result=(String)path.invoke(activity);
            assertTrue(result.startsWith("/api/recommendations?"));assertTrue(result.contains("q=Search%20title"));
        }
    }

    private Object read(Object object,String name)throws Exception{
        java.lang.reflect.Field field=object.getClass().getDeclaredField(name);field.setAccessible(true);return field.get(object);
    }

    @Test public void homeHasNoDuplicateCategoriesAndLibraryKeepsAllCategoriesReachable()throws Exception{
        try(MockWebServer server=new MockWebServer();ActivityController<MainActivity> lifecycle=Robolectric.buildActivity(MainActivity.class).create()){
            server.setDispatcher(new Dispatcher(){@Override public MockResponse dispatch(RecordedRequest request){
                return new MockResponse().setHeader("Content-Type","application/json").setBody("{\"items\":[],\"total\":0}");
            }});server.start();MainActivity activity=lifecycle.get();
            connect(activity,server);
            call(activity,"showLibrary");
            View root=(View)read(activity,"root");
            for(int[] size:new int[][]{{360,800},{320,640}}){
                root.measure(View.MeasureSpec.makeMeasureSpec(size[0],View.MeasureSpec.EXACTLY),View.MeasureSpec.makeMeasureSpec(size[1],View.MeasureSpec.EXACTLY));
                root.layout(0,0,size[0],size[1]);
                assertNull(root.findViewWithTag("homeCategories"));
                assertNull(findText(root,"我的媒体"));
                assertNotNull(findText(root,"推荐"));assertNotNull(findText(root,"最近"));assertNotNull(root.findViewWithTag("homeMore"));
                assertEquals(4,((com.google.android.material.bottomnavigation.BottomNavigationView)root.findViewWithTag("primaryNavigation")).getMenu().size());
            }
            root.findViewWithTag("nav:library").performClick();
            String[] kinds={"movie","series","vr","fans","other"};
            for(int i=0;i<kinds.length;i++){
                root=(View)read(activity,"root");
                assertNull(root.findViewWithTag("homeCategories"));
                com.google.android.material.tabs.TabLayout category=root.findViewWithTag("libraryCategory");assertNotNull(category);assertEquals(7,category.getTabCount());
                category.getTabAt(i+1).select();shadowOf(Looper.getMainLooper()).idle();
                assertEquals(kinds[i],read(activity,"kind"));
            }
        }
    }

    @Test public void actressWallRendersFromServerAndClickFiltersByActor()throws Exception{
        try(MockWebServer server=new MockWebServer();ActivityController<MainActivity> lifecycle=Robolectric.buildActivity(MainActivity.class).create()){
            server.setDispatcher(new Dispatcher(){@Override public MockResponse dispatch(RecordedRequest request){
                if(request.getPath().startsWith("/api/actresses"))return new MockResponse().setHeader("Content-Type","application/json")
                    .setBody("{\"total\":2,\"items\":[{\"name\":\"Star\",\"count\":5,\"rated\":3,\"average\":7.5,\"work_ids\":[1],\"photo\":\"/api/works/1/actors/0/photo\"},{\"name\":\"Other\",\"count\":1,\"rated\":0,\"average\":null,\"work_ids\":[2],\"photo\":null}]}");
                return new MockResponse().setHeader("Content-Type","application/json").setBody("{\"items\":[],\"total\":0}");
            }});server.start();MainActivity activity=lifecycle.get();
            connect(activity,server);
            call(activity,"showLibrary");
            activity.findViewById(android.R.id.content).findViewWithTag("nav:library").performClick();
            com.google.android.material.tabs.TabLayout category=activity.findViewById(android.R.id.content).findViewWithTag("libraryCategory");assertNotNull(category);category.getTabAt(6).select();shadowOf(Looper.getMainLooper()).idle();
            long deadline=System.currentTimeMillis()+5000;
            while(findText(activity.findViewById(android.R.id.content),"Star")==null&&System.currentTimeMillis()<deadline){Thread.sleep(15);shadowOf(Looper.getMainLooper()).idle();}
            assertNotNull("女演员墙应渲染演员卡片",findText(activity.findViewById(android.R.id.content),"Star"));
            assertNotNull(findText(activity.findViewById(android.R.id.content),"5 部作品"));assertNotNull(findText(activity.findViewById(android.R.id.content),"均分 7.5 · 已评分 3"));
            View star=findText(activity.findViewById(android.R.id.content),"Star");((View)star.getParent()).performClick();
            Method path=MainActivity.class.getDeclaredMethod("listPath");path.setAccessible(true);
            long filterDeadline=System.currentTimeMillis()+5000;
            while(!((String)path.invoke(activity)).contains("actor=Star")&&System.currentTimeMillis()<filterDeadline){Thread.sleep(15);shadowOf(Looper.getMainLooper()).idle();}
            assertTrue(((String)path.invoke(activity)).contains("actor=Star"));
        }
    }
}
