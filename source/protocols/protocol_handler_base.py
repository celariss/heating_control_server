from .protocol_handler_callbacks import ProtocolHandlerCallbacks

class ProtocolClientBase:
    def is_connected(self)->bool:
        return False

class ProtocolHandlerBase:
    def __init__(self, clients_config: list, callbacks: ProtocolHandlerCallbacks):
        pass

    def stop(self):
        pass

    # return the string identifying this type of protocol in configuration file
    # (as child of the "protocols" node)
    def get_protocol_type() -> str:
        pass

    def get_protocol_client_by_name(self, protocol_client_name: str) -> ProtocolClientBase:
        pass

    def connect(self):
        pass

    def is_connected(self)->bool:
        return False

    def disconnect(self):
        pass

    # protocol_params content depends on the protocol handler implementation
    def send_message(self, protocol_client_name: str, protocol_params:dict):
        pass