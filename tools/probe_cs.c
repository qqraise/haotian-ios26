// probe_cs.c: what does Security actually see for a detached-signature file?
//
// Runs where launchd_cache_loader runs (as its replacement) and prints, to the console:
//   - the file's stat, byte count, SHA-1 and first 16 bytes (so the device's read path can be
//     compared with the .sig's page hashes computed on the host)
//   - the three calls launchd_cache_loader makes, with their OSStatus
//   - the CFError description and the signing information Security builds
// Exits 0: the boot task becomes a no-op, launchd carries on and dies of "No service cache".

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include <CommonCrypto/CommonDigest.h>
#include <CoreFoundation/CoreFoundation.h>
#include <Security/Security.h>

static void hex(const unsigned char *p, size_t n, char *out)
{
	static const char d[] = "0123456789abcdef";
	for (size_t i = 0; i < n; i++) {
		out[2 * i] = d[p[i] >> 4];
		out[2 * i + 1] = d[p[i] & 15];
	}
	out[2 * n] = 0;
}

static unsigned char *slurp(const char *path, size_t *out_len, long long *st_size)
{
	struct stat st;
	if (stat(path, &st) == 0)
		*st_size = (long long)st.st_size;
	else
		*st_size = -1;
	int fd = open(path, O_RDONLY);
	if (fd < 0) {
		printf("PROBE open(%s) failed errno=%d\n", path, errno);
		return NULL;
	}
	size_t cap = (st_size > 0 ? (size_t)*st_size : 65536) + 1;
	unsigned char *buf = malloc(cap);
	size_t got = 0;
	for (;;) {
		ssize_t n = read(fd, buf + got, cap - got);
		if (n <= 0)
			break;
		got += (size_t)n;
		if (got == cap)
			break;
	}
	close(fd);
	*out_len = got;
	return buf;
}

static void describe(CFStringRef label, CFErrorRef err)
{
	if (!err)
		return;
	CFStringRef d = CFErrorCopyDescription(err);
	char buf[1024] = {0};
	if (d) {
		CFStringGetCString(d, buf, sizeof(buf) - 1, kCFStringEncodingUTF8);
		printf("PROBE %s=%s\n", label ? "errdesc" : "err", buf);
	}
}

int main(int argc, char **argv)
{
	const char *code = argc > 1 ? argv[1] : "/System/Library/xpc/launchd.plist";
	const char *sigp = argc > 2 ? argv[2] : "/System/Library/xpc/launchd.plist.sig";

	long long csize = -1, ssize = -1;
	size_t clen = 0, slen = 0;
	unsigned char *cbuf = slurp(code, &clen, &csize);
	unsigned char *sbuf = slurp(sigp, &slen, &ssize);
	printf("PROBE code=%s stat=%lld read=%zu\n", code, csize, clen);
	printf("PROBE sig =%s stat=%lld read=%zu\n", sigp, ssize, slen);

	if (cbuf && clen) {
		unsigned char dg[CC_SHA1_DIGEST_LENGTH];
		char h[2 * CC_SHA1_DIGEST_LENGTH + 1], f[33];
		CC_SHA1(cbuf, (CC_LONG)clen, dg);
		hex(dg, CC_SHA1_DIGEST_LENGTH, h);
		hex(cbuf, 16, f);
		printf("PROBE sha1=%s first16=%s\n", h, f);
	}
	if (sbuf && slen >= 12)
		printf("PROBE sighead=%02x%02x%02x%02x len=%02x%02x%02x%02x\n",
		       sbuf[0], sbuf[1], sbuf[2], sbuf[3], sbuf[4], sbuf[5], sbuf[6], sbuf[7]);

	CFURLRef url = CFURLCreateFromFileSystemRepresentation(kCFAllocatorDefault,
	                                                       (const UInt8 *)code, strlen(code), false);
	SecStaticCodeRef sc = NULL;
	OSStatus r = SecStaticCodeCreateWithPath(url, 0, &sc);
	printf("PROBE create=%d\n", (int)r);
	if (r != 0 || sc == NULL)
		return 0;

	if (sbuf) {
		CFDataRef sd = CFDataCreate(kCFAllocatorDefault, sbuf, (CFIndex)slen);
		OSStatus r2 = SecCodeSetDetachedSignature(sc, sd, 0);
		printf("PROBE setdetached=%d\n", (int)r2);
	}

	CFErrorRef err = NULL;
	OSStatus r3 = SecStaticCodeCheckValidityWithErrors(sc, 6, NULL, &err);
	printf("PROBE check=%d\n", (int)r3);
	describe(CFSTR("x"), err);

	CFDictionaryRef info = NULL;
	OSStatus r4 = SecCodeCopySigningInformation(sc, kSecCSSigningInformation, &info);
	printf("PROBE info=%d\n", (int)r4);
	if (info) {
		CFStringRef s = CFStringCreateWithFormat(kCFAllocatorDefault, NULL,
		                                        CFSTR("info=%@"), info);
		if (s) {
			char buf[2048] = {0};
			CFStringGetCString(s, buf, sizeof(buf) - 1, kCFStringEncodingUTF8);
			printf("PROBE info dict=%s\n", buf);
		}
	}

	// and the same check with no flags at all, for contrast
	CFErrorRef err2 = NULL;
	OSStatus r5 = SecStaticCodeCheckValidityWithErrors(sc, 0, NULL, &err2);
	printf("PROBE check0=%d\n", (int)r5);
	describe(CFSTR("y"), err2);

	(void)argc;
	return 0;
}
