"""Forward each UDP datagram unchanged; no decoding, joining or replay."""
import argparse
import ipaddress
import socket
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phone', required=True, type=ipaddress.IPv4Address)
    parser.add_argument('--listen', default='0.0.0.0', help='Local bind address; default listens on all computer network cards')
    parser.add_argument('--port', type=int, default=9000)
    parser.add_argument('--phone-port', type=int, default=9000)
    args = parser.parse_args()
    if str(args.phone) == args.listen or str(args.phone) == '0.0.0.0':
        parser.error('Phone address must differ from the computer listening address.')
    target = (str(args.phone), args.phone_port)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as incoming, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as outgoing:
        # Do not use SO_REUSEADDR: another receiver must not steal ESP packets.
        incoming.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024 * 1024)
        try:
            incoming.bind((args.listen, args.port))
        except OSError as error:
            if getattr(error, 'winerror', None) == 10048 or getattr(error, 'errno', None) == 10048:
                parser.exit(1, 'UDP port %d is already in use. A forwarder may already be running; close the other window before starting a new one.\n' % args.port)
            if getattr(error, 'winerror', None) == 10049:
                parser.exit(1, 'The selected computer listen address is not active. Use the default all-network mode.\n')
            parser.exit(1, 'Cannot bind UDP port %d: %s\n' % (args.port, error))
        incoming.settimeout(1)
        print('Listening computer %s:%d -> phone %s:%d' % (args.listen, args.port, *target), flush=True)
        print('Keep the phone app in foreground and start listening. Ctrl+C stops forwarding.', flush=True)
        count = size = failures = 0
        report = time.monotonic()
        try:
            while True:
                try:
                    payload, sender = incoming.recvfrom(65535)
                except socket.timeout:
                    if time.monotonic() - report >= 5:
                        print('Waiting; forwarded=%d bytes=%d send_errors=%d' % (count, size, failures), flush=True)
                        report = time.monotonic()
                    continue
                try:
                    outgoing.sendto(payload, target)
                    count += 1
                    size += len(payload)
                except OSError as error:
                    failures += 1
                    if failures == 1:
                        print('Send error: %s' % error, flush=True)
                if count == 1 or time.monotonic() - report >= 5:
                    print('ESP %s:%d | forwarded=%d bytes=%d send_errors=%d' % (*sender, count, size, failures), flush=True)
                    report = time.monotonic()
        except KeyboardInterrupt:
            print('\nStopped. Forwarded %d datagrams.' % count)


if __name__ == '__main__':
    main()
