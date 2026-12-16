"""Test example helper function."""

import ssl
from unittest import mock

import pytest

from examples import helper


class TestHelperExamples:
    """Test helper functions in examples."""

    def test_commandline_server_defaults(self):
        """Test defaults."""
        args = helper.get_commandline(server=True, cmdline=[])
        assert args.comm == "tcp"
        assert args.log == "info"
        assert args.baudrate == 9600
        assert args.framer
        assert args.port
        assert not args.device_ids
        assert not args.context

    def test_commandline_client_defaults(self):
        """Test defaults."""
        args = helper.get_commandline(server=False, cmdline=[])
        assert args.comm == "tcp"
        assert args.log == "info"
        assert args.baudrate == 9600
        assert args.host == "127.0.0.1"
        assert args.framer
        assert args.port

    def test_commandline(self):
        """Test defaults."""
        args = helper.get_commandline(
            server=False, cmdline=["--log", "debug", "--comm", "udp"]
        )
        assert args.comm == "udp"
        assert args.log == "debug"

    @pytest.mark.parametrize("suffix", ["crt", "key"])
    def test_certificate(self, suffix):
        """Test certificate."""
        path = helper.get_certificate(suffix)
        with open(path, encoding="utf-8"):
            pass

    def test_certificate_illegal(self):
        """Test illegal path."""
        with (
            mock.patch("examples.helper.os.getcwd", return_value="no/good/path"),
            pytest.raises(RuntimeError),
        ):
            helper.get_certificate("crt")

    @staticmethod
    def _tls_handshake(client_ctx, server_ctx):
        """Run a TLS handshake in memory and return the client side."""
        client_in, client_out, server_in, server_out = (
            ssl.MemoryBIO() for _ in range(4)
        )
        client = client_ctx.wrap_bio(client_in, client_out)
        server = server_ctx.wrap_bio(server_in, server_out, server_side=True)
        pending = [client, server]
        while pending:
            for side in list(pending):
                try:
                    side.do_handshake()
                    pending.remove(side)
                except ssl.SSLWantReadError:
                    pass
            server_in.write(client_out.read())
            client_in.write(server_out.read())
        return client

    def test_generate_ssl_client_verifies_server(self):
        """Test the example client verifies the server, the server does not require a client cert."""
        client_ctx = helper.generate_ssl(
            False,
            certfile=helper.get_certificate("crt"),
            keyfile=helper.get_certificate("key"),
        )
        server_ctx = helper.generate_ssl(
            True,
            certfile=helper.get_certificate("crt"),
            keyfile=helper.get_certificate("key"),
        )
        assert client_ctx.verify_mode == ssl.CERT_REQUIRED
        assert server_ctx.verify_mode == ssl.CERT_NONE

    def test_generate_ssl_client_accepts_trusted_server(self):
        """Test the example client completes the handshake with the example server."""
        client_ctx = helper.generate_ssl(
            False,
            certfile=helper.get_certificate("crt"),
            keyfile=helper.get_certificate("key"),
        )
        server_ctx = helper.generate_ssl(
            True,
            certfile=helper.get_certificate("crt"),
            keyfile=helper.get_certificate("key"),
        )
        client = self._tls_handshake(client_ctx, server_ctx)
        assert client.getpeercert(binary_form=True)

    def test_generate_ssl_client_rejects_untrusted_server(self):
        """Test a client that does not trust the example cert rejects the example server."""
        server_ctx = helper.generate_ssl(
            True,
            certfile=helper.get_certificate("crt"),
            keyfile=helper.get_certificate("key"),
        )
        # A client that verifies the peer but trusts no CA (so not the example
        # certificate). check_hostname is off, so wrap_bio needs no server_hostname.
        untrusted_client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        untrusted_client.check_hostname = False
        untrusted_client.verify_mode = ssl.CERT_REQUIRED
        with pytest.raises(ssl.SSLCertVerificationError):
            self._tls_handshake(untrusted_client, server_ctx)
