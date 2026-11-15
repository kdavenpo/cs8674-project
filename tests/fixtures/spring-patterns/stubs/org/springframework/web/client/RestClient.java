package org.springframework.web.client;
import java.util.function.Function;
public interface RestClient {
  interface UriBuilder { UriBuilder path(String p); UriBuilder queryParam(String n, Object v); java.net.URI build(); }
  interface Spec { Spec uri(Function<UriBuilder, java.net.URI> f); Spec uri(String uri, Object... vars); Resp retrieve(); }
  interface Resp { <T> T body(Class<T> c); }
  Spec get(); Spec post();
}
