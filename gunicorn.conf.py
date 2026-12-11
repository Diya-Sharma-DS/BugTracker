# One process with threads: the model is loaded once, and the in-memory rate limiter and
# Prometheus counters stay consistent. Before adding workers, move the limiter to Redis
# and enable prometheus_client multiprocess mode.
bind = "0.0.0.0:8000"
workers = 1
threads = 8
timeout = 60
accesslog = None  # the application writes its own structured request log
errorlog = "-"
control_socket_disable = True  # unused, and the container user has no home
