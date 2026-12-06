#!/usr/bin/env python3
import os
import http.server
import ssl

server_address = ('0.0.0.0', 8090)
httpd = http.server.HTTPServer(server_address, http.server.SimpleHTTPRequestHandler)

context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain(
    certfile=os.path.expanduser("~/mqtt/data/certs/natacha.crt"),
    keyfile=os.path.expanduser("~/mqtt/data/certs/natacha.key")
)
httpd.socket = context.wrap_socket(httpd.socket, server_side=True)

print("Serveur HTTPS Natacha démarré sur https://0.0.0.0:8090")
httpd.serve_forever()
