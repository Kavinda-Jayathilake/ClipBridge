import time

from zeroconf import ServiceBrowser, ServiceListener, Zeroconf


class Listener(ServiceListener):
    def add_service(self, zc, type_, name):
        info = zc.get_service_info(type_, name)
        print("found:", name, info.parsed_addresses(), info.port, info.properties)

    def update_service(self, zc, type_, name):
        pass

    def remove_service(self, zc, type_, name):
        print("gone:", name)


zc = Zeroconf()
ServiceBrowser(zc, "_clipbridge._tcp.local.", Listener())
time.sleep(8)
zc.close()
