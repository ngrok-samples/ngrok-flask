import ngrok, os
def when_ready(server):
    host, port = server.address[0][:2] if isinstance(server.address[0], tuple) else ("127.0.0.1", 5071)
    listener = ngrok.forward(f"{host}:{port}", authtoken_from_env=True)
    server.log.info("URL %s from master pid %s", listener.url(), os.getpid())
def on_exit(server):
    ngrok.kill()
