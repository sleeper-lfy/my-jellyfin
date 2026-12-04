package net.lumen.media;

import android.content.Context;
import okhttp3.mockwebserver.MockResponse;
import okhttp3.mockwebserver.MockWebServer;
import okhttp3.mockwebserver.RecordedRequest;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import java.util.concurrent.TimeUnit;

import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33)
public class ProgressRecoveryTest {
    @Test public void reconnectSendsOnlyLatestPositionAndDropsItAfterServerDecision()throws Exception{
        Context context=RuntimeEnvironment.getApplication();
        try(MockWebServer server=new MockWebServer();MockWebServer other=new MockWebServer()){
            server.start();other.start();
            Api api=new Api(new Connection(server.url("/").toString(),"synthetic-access-token-for-test"));
            Api otherApi=new Api(new Connection(other.url("/").toString(),"synthetic-access-token-for-test"));
            ProgressRecovery.Session session=new ProgressRecovery.Session(7,new JSONObject()
                .put("session_id","sample").put("identity","digest").put("revision","1738340000000000000"));
            ProgressRecovery.remember(context,api.connection,session,60,false);
            ProgressRecovery.remember(context,api.connection,session,73,false);
            ProgressRecovery.flush(context,otherApi);
            assertEquals(0,other.getRequestCount());
            server.enqueue(new MockResponse().setBody("{\"ok\":true,\"applied\":false}"));
            ProgressRecovery.flush(context,api);
            RecordedRequest request=server.takeRequest(1,TimeUnit.SECONDS);
            assertNotNull(request);
            assertEquals("/api/playback/recover",request.getPath());
            JSONObject payload=new JSONObject(request.getBody().readUtf8());
            assertEquals(73.0,payload.getDouble("position"),0);
            assertEquals("1738340000000000000",payload.getString("revision"));
            assertFalse(payload.has("session"));
            ProgressRecovery.flush(context,api);
            assertEquals(1,server.getRequestCount());
        }
    }

    @Test public void connectionProbeDistinguishesCredentialsAndProtocol()throws Exception{
        try(MockWebServer server=new MockWebServer()){
            server.start();
            Api api=new Api(new Connection(server.url("/").toString(),"synthetic-access-token-for-test"));
            server.enqueue(new MockResponse().setResponseCode(401));
            assertTrue(assertThrows(java.io.IOException.class,api::checkConnection).getMessage().contains("访问密钥验证未通过"));
            server.enqueue(new MockResponse().setBody("{\"api_version\":2}"));
            assertTrue(assertThrows(java.io.IOException.class,api::checkConnection).getMessage().contains("协议版本不兼容"));
            server.enqueue(new MockResponse().setBody("{\"api_version\":1}"));
            assertEquals(1,api.checkConnection().getInt("api_version"));
        }
    }
}
