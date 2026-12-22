{application, 'rabbitmq_peer_discovery_k8s', [
	{description, "Kubernetes-based RabbitMQ peer discovery backend"},
	{vsn, "4.1.8"},
	{id, "63fdc3f"},
	{modules, ['rabbit_peer_discovery_k8s','rabbitmq_peer_discovery_k8s']},
	{registered, []},
	{applications, [kernel,stdlib,rabbit_common,rabbitmq_peer_discovery_common,rabbit]},
	{optional_applications, []},
	{env, []}
]}.