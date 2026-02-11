# Application Layer

The application layer implements the protocols that applications use to communicate. This section covers DNS, HTTP, and TLS.

## Learning Objectives

After completing this section, you will be able to:

1. Explain how DNS resolves names to IP addresses
2. Understand HTTP request/response lifecycle
3. Describe TLS handshake and security properties
4. Analyze HTTP/2 and HTTP/3 improvements
5. Understand common patterns (CDN, load balancing)

## Key Concepts

### DNS (Domain Name System)

Translates human-readable names to IP addresses.

**Hierarchy**:
```
                    . (root)
                   /|\
                  / | \
                com org net
               /|\
              / | \
        google  example  ...
           |
          www
```

**Record Types**:
| Type | Purpose | Example |
|------|---------|---------|
| A | IPv4 address | example.com -> 93.184.216.34 |
| AAAA | IPv6 address | example.com -> 2606:2800:220:1:... |
| CNAME | Alias | www.example.com -> example.com |
| MX | Mail server | example.com -> mail.example.com |
| NS | Name server | example.com -> ns1.example.com |
| TXT | Text data | SPF, DKIM records |

**Resolution Process**:
```
1. Client asks recursive resolver (e.g., 8.8.8.8)
2. Resolver asks root servers for .com NS
3. Resolver asks .com NS for example.com NS
4. Resolver asks example.com NS for www.example.com A
5. Resolver caches result, returns to client
```

**DNS Caching**: TTL (Time To Live) determines cache duration

### HTTP (HyperText Transfer Protocol)

Request-response protocol for the web.

**Request Format**:
```
GET /path/to/resource HTTP/1.1
Host: www.example.com
User-Agent: Mozilla/5.0
Accept: text/html
Connection: keep-alive

[optional body for POST/PUT]
```

**Response Format**:
```
HTTP/1.1 200 OK
Content-Type: text/html
Content-Length: 1234
Cache-Control: max-age=3600

<!DOCTYPE html>
<html>...
```

**HTTP Methods**:
| Method | Idempotent | Safe | Purpose |
|--------|------------|------|---------|
| GET | Yes | Yes | Retrieve resource |
| HEAD | Yes | Yes | Get headers only |
| POST | No | No | Create resource |
| PUT | Yes | No | Update/replace resource |
| DELETE | Yes | No | Delete resource |
| PATCH | No | No | Partial update |

**Status Codes**:
| Range | Category | Examples |
|-------|----------|----------|
| 1xx | Informational | 101 Switching Protocols |
| 2xx | Success | 200 OK, 201 Created, 204 No Content |
| 3xx | Redirection | 301 Moved Permanently, 304 Not Modified |
| 4xx | Client Error | 400 Bad Request, 401 Unauthorized, 404 Not Found |
| 5xx | Server Error | 500 Internal Server Error, 503 Service Unavailable |

### HTTP/1.1 vs HTTP/2 vs HTTP/3

**HTTP/1.1 Limitations**:
- One request per TCP connection at a time (head-of-line blocking)
- Text-based headers (verbose)
- No server push

**HTTP/2 Improvements**:
- Binary protocol
- Multiplexing: multiple requests on single connection
- Header compression (HPACK)
- Server push
- Stream prioritization

**HTTP/3 (QUIC)**:
- Built on UDP (not TCP)
- Eliminates TCP head-of-line blocking
- Built-in TLS 1.3
- Connection migration (IP address change OK)

### TLS (Transport Layer Security)

Provides encryption, authentication, and integrity.

**TLS 1.3 Handshake**:
```
Client                              Server
  |                                   |
  |-- ClientHello (supported ciphers) |
  |   + key_share                     |
  |                                   |
  |   ServerHello (chosen cipher)  ---|
  |   + key_share                     |
  |   {EncryptedExtensions}           |
  |   {Certificate}                   |
  |   {CertificateVerify}             |
  |   {Finished}                      |
  |                                   |
  |-- {Finished} ---------------------|
  |                                   |
  |== Application Data ============== |
```

**Key exchange happens in 1 RTT** (vs 2 RTT in TLS 1.2)

**Security Properties**:
- **Confidentiality**: Data encrypted
- **Integrity**: Data tampering detected
- **Authentication**: Server (and optionally client) verified

### Common Patterns

**Content Delivery Networks (CDN)**:
- Cache content at edge servers near users
- Reduce latency, offload origin server
- DNS-based routing to nearest edge

**Load Balancing**:
- Distribute requests across multiple servers
- Types: Round-robin, least connections, weighted
- Layer 4 (TCP) vs Layer 7 (HTTP)

**Reverse Proxy**:
- Sits in front of servers
- TLS termination, caching, compression
- Examples: nginx, HAProxy

### HTTP Caching

**Cache-Control Directives**:
```
Cache-Control: max-age=3600        # Cache for 1 hour
Cache-Control: no-cache            # Must revalidate
Cache-Control: no-store            # Don't cache at all
Cache-Control: private             # Only browser can cache
Cache-Control: public              # Proxies can cache
```

**Conditional Requests**:
```
# Using ETag:
GET /resource
If-None-Match: "abc123"

# Using Last-Modified:
GET /resource
If-Modified-Since: Tue, 15 Nov 2024 12:00:00 GMT

# Server responds:
304 Not Modified (use cached version)
```

## References

- Computer Networking: A Top-Down Approach: Chapters 2, 8
- High Performance Browser Networking - Ilya Grigorik
- RFC 7540 (HTTP/2), RFC 9000 (QUIC)
- RFC 8446 (TLS 1.3)

## Exercises

1. **[http_analysis.md](./exercises/http_analysis.md)**: Analyze HTTP traffic
2. **[dns_resolution.md](./exercises/dns_resolution.md)**: DNS lookup exercises

## Key Insights

1. **DNS is hierarchical caching**: Scalability through delegation and caching
2. **HTTP is stateless**: Each request is independent; state via cookies/sessions
3. **HTTP/2 multiplexing**: One TCP connection, many logical streams
4. **TLS trust model**: Certificate authorities (CAs) vouch for servers
5. **CDNs trade consistency for latency**: Cache invalidation is hard
