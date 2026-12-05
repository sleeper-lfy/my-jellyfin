package net.lumen.media;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;

final class Api {
    static final class StatusException extends java.io.IOException {
        final int status;
        StatusException(int status,String message){super(message);this.status=status;}
    }
    static final class Cancellation {
        private volatile boolean stopped;
        private volatile HttpURLConnection connection;
        boolean cancelled(){return stopped;}
        void cancel(){stopped=true;HttpURLConnection current=connection;if(current!=null)java.util.concurrent.CompletableFuture.runAsync(current::disconnect);}
        void attach(HttpURLConnection value)throws Exception{connection=value;if(stopped){value.disconnect();throw new java.io.InterruptedIOException("请求已取消");}}
        void check()throws Exception{if(stopped||Thread.currentThread().isInterrupted())throw new java.io.InterruptedIOException("请求已取消");}
    }
    final Connection connection;
    Api(Connection connection) { this.connection=connection; }
    byte[] fetch(String path, JSONObject body, int maximum) throws Exception {
        return fetch(path,body,maximum,null);
    }
    private byte[] fetch(String path, JSONObject body, int maximum,Cancellation cancellation) throws Exception {
        return fetch(path,body,maximum,cancellation,null);
    }
    private byte[] fetch(String path, JSONObject body, int maximum, Cancellation cancellation,
                         java.util.function.Consumer<String> modifiedDate) throws Exception {
        if(cancellation!=null)cancellation.check();
        if(!path.startsWith("/api/") || path.contains(".."))throw new Exception("无效服务端路径");
        HttpURLConnection request=(HttpURLConnection)new URL(connection.base+path).openConnection();
        request.setConnectTimeout(6000);request.setReadTimeout(12000);request.setInstanceFollowRedirects(false);
        request.setRequestProperty("Authorization","Bearer "+connection.token);
        try {
            if(cancellation!=null)cancellation.attach(request);
            if(body!=null) {
                byte[] bytes=body.toString().getBytes(StandardCharsets.UTF_8);
                request.setRequestMethod("POST");request.setDoOutput(true);request.setFixedLengthStreamingMode(bytes.length);
                request.setRequestProperty("Content-Type","application/json");
                try(java.io.OutputStream output=request.getOutputStream()){output.write(bytes);}
            }
            int status=request.getResponseCode();
            if(status==401)throw new StatusException(status,"访问密钥不正确，请重新连接电脑");
            if(status<200 || status>=300)throw new StatusException(status,"服务端返回 "+status+"，请检查电脑端服务与媒体文件");
            if(modifiedDate!=null)modifiedDate.accept(request.getHeaderField("X-Lumen-Video-Modified-Date"));
            try(InputStream input=request.getInputStream();ByteArrayOutputStream output=new ByteArrayOutputStream()) {
                byte[] buffer=new byte[8192];int count;
                while((count=input.read(buffer))!=-1) {
                    if(cancellation!=null)cancellation.check();
                    if(output.size()+count>maximum)throw new Exception("响应超过大小限制");
                    output.write(buffer,0,count);
                }
                return output.toByteArray();
            }
        } finally {request.disconnect();if(cancellation!=null)cancellation.connection=null;}
    }
    JSONObject get(String path) throws Exception {return new JSONObject(new String(fetch(path,null,4_000_000),StandardCharsets.UTF_8));}
    JSONObject get(String path,Cancellation cancellation) throws Exception {return new JSONObject(new String(fetch(path,null,4_000_000,cancellation),StandardCharsets.UTF_8));}
    JSONObject post(String path,JSONObject body) throws Exception {return new JSONObject(new String(fetch(path,body,4_000_000),StandardCharsets.UTF_8));}
    JSONObject post(String path,JSONObject body,Cancellation cancellation) throws Exception {return new JSONObject(new String(fetch(path,body,4_000_000,cancellation),StandardCharsets.UTF_8));}
    JSONObject checkConnection() throws Exception {
        try {
            JSONObject info=get("/api/info");
            if(info.optInt("api_version")!=1)throw new java.io.IOException("已连通电脑，但服务端协议版本不兼容。");
            return info;
        }catch(StatusException failure){
            if(failure.status==401||failure.status==403)throw new java.io.IOException("已连通电脑，访问密钥验证未通过。请复制电脑端当前密钥。");
            if(failure.status==404)throw new java.io.IOException("已连通此地址，但未找到 Lumen 服务。请核对端口。");
            throw new java.io.IOException("已连通电脑，但服务未正常响应（HTTP "+failure.status+"）。请查看电脑端服务状态。");
        }catch(java.net.UnknownHostException failure){
            throw new java.io.IOException("无法解析电脑地址。请从自动发现结果选择，或核对局域网 IP。");
        }catch(java.net.ConnectException|java.net.NoRouteToHostException failure){
            throw new java.io.IOException("无法连接电脑端口。请确认服务已启动、手机和电脑在同一网络，以及防火墙允许该端口。");
        }catch(java.net.SocketTimeoutException failure){
            throw new java.io.IOException("电脑未在等待时间内响应。请核对电脑是否休眠、网络是否互通，以及端口是否被防火墙拦截。");
        }catch(javax.net.ssl.SSLException failure){
            throw new java.io.IOException("HTTPS 连接校验失败。请核对电脑端地址所用协议和证书。");
        }catch(org.json.JSONException failure){
            throw new java.io.IOException("已连通此地址，但响应无法识别为 Lumen 服务。请核对端口。");
        }
    }
    Bitmap image(String path) throws Exception {
        return image(path,null);
    }
    Bitmap image(String path,Cancellation cancellation) throws Exception {
        return imageResult(path,cancellation).bitmap;
    }
    static final class ImageResult {
        final Bitmap bitmap;
        final String modifiedDate;
        ImageResult(Bitmap bitmap,String modifiedDate){this.bitmap=bitmap;this.modifiedDate=modifiedDate;}
    }
    ImageResult imageResult(String path,Cancellation cancellation) throws Exception {
        String[] modifiedDate={null};
        byte[] bytes=fetch(path,null,10_000_000,cancellation,value->modifiedDate[0]=value);
        if(cancellation!=null)cancellation.check();
        BitmapFactory.Options options=new BitmapFactory.Options();options.inJustDecodeBounds=true;BitmapFactory.decodeByteArray(bytes,0,bytes.length,options);
        if(options.outWidth<=0 || options.outHeight<=0 || (long)options.outWidth*options.outHeight>40_000_000)throw new Exception("无效图片");
        options.inJustDecodeBounds=false;options.inSampleSize=1;
        while(Math.max(options.outWidth,options.outHeight)/options.inSampleSize>1600)options.inSampleSize*=2;
        while(options.outWidth/options.inSampleSize>800)options.inSampleSize*=2;
        String date=modifiedDate[0];
        return new ImageResult(BitmapFactory.decodeByteArray(bytes,0,bytes.length,options),
            date!=null&&date.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}")?date:"");
    }
}
