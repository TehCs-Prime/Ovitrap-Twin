// Public certificate of our broker, made by bridge/vm_setup.sh. The trap uses it to check that it
// talks to the real broker. This is not a secret. The same as cloud/app/broker_ca.pem.
#pragma once

const char* BROKER_CA = R"PEM(
-----BEGIN CERTIFICATE-----
MIIBpjCCAU2gAwIBAgIULYFTJKlTaUvBGRLuw0wxijpsF+kwCgYIKoZIzj0EAwIw
ITEfMB0GA1UEAwwWT3ZpdHJhcCBUd2luIGJyb2tlciBDQTAeFw0yNjEyMjQxNDE3
NDlaFw0yNzEyMjQxNDE3NDlaMCExHzAdBgNVBAMMFk92aXRyYXAgVHdpbiBicm9r
ZXIgQ0EwWTATBgcqhkjOPQIBBggqhkjOPQMBBwNCAATU1IHR2w7+4GQbMshkxCpJ
ClgUn5sJnKiGq1CM3LrrTbU8oR9W3+OoNWWKhne76EcntgzxRwP8GmLmiZGIc9Ac
o2MwYTAdBgNVHQ4EFgQUHcq8u5BQr+it3N4P9Q4fCpkh6uYwHwYDVR0jBBgwFoAU
Hcq8u5BQr+it3N4P9Q4fCpkh6uYwDwYDVR0TAQH/BAUwAwEB/zAOBgNVHQ8BAf8E
BAMCAQYwCgYIKoZIzj0EAwIDRwAwRAIgfUmAVpvOH8aFWmtL7GmuRA+bVbJDoLFp
1ASIl3uqnUQCIA4yJJ+JwDpkgpHYedeCIZw5e+zdXNmAZYUzugxY7ecz
-----END CERTIFICATE-----
)PEM";
