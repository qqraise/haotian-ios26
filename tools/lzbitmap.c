/*
 * LZBITMAP decompression for decmpfs type 13/14 (Apple Archive's lzbitmap), as used by the
 * iOS 26 cryptex volumes.  Ported from apfs-fuse's ApfsLib/Util.cpp (Simon Gander, GPLv2)
 * so that the ios26 layout can be extracted on Linux; the logging calls are dropped.
 *
 * Type 14 keeps the pieces in the com.apple.ResourceFork attribute, and that fork is not an
 * HFS resource fork like type 4's: it starts with a table of little-endian uint32 offsets,
 * one per 64 KB piece.  A piece whose first byte is 0xFF is stored as it is.
 *
 * build: gcc -O2 -fPIC -shared -o liblzbitmap.so lzbitmap.c
 */
#include <stdint.h>
#include <stddef.h>
#include <string.h>

static size_t lzbitmap_decode(uint8_t *dst, size_t dst_size, const uint8_t *src, size_t src_size)
{
	uint8_t scratch[0x4000];   /* RLE output from 0, nibble input from 0x2000 */
	uint8_t token_map_bmp[16];
	uint8_t token_map_tkn[16];
	const uint8_t *inp = src;
	const uint8_t *in_end = src + src_size;
	uint8_t *outp = dst;
	const uint8_t *out_end = dst + dst_size;
	const uint8_t *block_end, *bitmaps, *literals, *distances, *p;
	const uint8_t tkn_split = 3;
	uint32_t compressed_size, uncompressed_size;
	uint32_t distances_offset, bitmap_offset, token_offset;
	uint32_t ntoken, tmp_size, rlecnt, dist, bp, dp, lp;
	uint16_t bitbuf;
	unsigned n, m, o;
	int nbits;
	uint8_t flags, t, bmp, tkn;

	if (src_size < 4)
		return 0;
	if (inp[0] != 'Z' || inp[1] != 'B' || inp[2] != 'M' || (inp[3] & 0xF0) != 0)
		return 0;
	flags = inp[3];
	if (flags != 9)
		return 0;
	inp += 4;

	for (;;) {
		if (inp + 6 > in_end)
			break;
		compressed_size = inp[0] | ((uint32_t)inp[1] << 8) | ((uint32_t)inp[2] << 16);
		uncompressed_size = inp[3] | ((uint32_t)inp[4] << 8) | ((uint32_t)inp[5] << 16);
		if (compressed_size == 6)                 /* end of stream */
			break;
		if (compressed_size == uncompressed_size + 6) {   /* stored as it is */
			if (outp + uncompressed_size > out_end || inp + compressed_size > in_end)
				break;
			memcpy(outp, inp + 6, uncompressed_size);
			outp += uncompressed_size;
			inp += compressed_size;
			continue;
		}
		if (inp + 15 > in_end || compressed_size < 0x11)
			break;
		distances_offset = inp[6] | ((uint32_t)inp[7] << 8) | ((uint32_t)inp[8] << 16);
		bitmap_offset = inp[9] | ((uint32_t)inp[10] << 8) | ((uint32_t)inp[11] << 16);
		token_offset = inp[12] | ((uint32_t)inp[13] << 8) | ((uint32_t)inp[14] << 16);
		literals = inp + 15;
		distances = inp + distances_offset;
		bitmaps = inp + bitmap_offset;
		p = inp + compressed_size - 0x11;

		for (n = 0; n < tkn_split; n++) {
			token_map_bmp[n] = 0;
			token_map_tkn[n] = n;
		}
		nbits = 0;
		bitbuf = 0;
		for (; n < 15; n++) {
			while (nbits < 10) {
				bitbuf |= (uint16_t)(*p) << nbits;
				nbits += 8;
				p++;
			}
			token_map_bmp[n] = bitbuf & 0xFF;
			token_map_tkn[n] = (bitbuf >> 8) & 3;
			bitbuf >>= 10;
			nbits -= 10;
		}

		ntoken = (uncompressed_size + 7) >> 3;
		tmp_size = compressed_size - token_offset - 0x11;
		if (tmp_size > 0x1000)                     /* scratch holds 0x1000 nibbles */
			break;
		for (n = 0; n < tmp_size; n++) {
			scratch[2 * n + 0x2000] = inp[token_offset + n] & 0xF;
			scratch[2 * n + 0x2001] = inp[token_offset + n] >> 4;
		}
		tmp_size *= 2;
		p = scratch + 0x2000;
		o = 0;
		for (n = 0; n < tmp_size; n++) {
			t = p[n];
			if (t == 0xF) {
				t = p[n - 1];
				rlecnt = 3;
				do {
					n++;
					if (n >= tmp_size)
						return 0;
					rlecnt += p[n];
				} while (p[n] == 0xF);
				for (m = 0; m < rlecnt; m++) {
					if (o >= 0x2000)
						return 0;
					scratch[o++] = t;
				}
			} else {
				if (o >= 0x2000)
					return 0;
				scratch[o++] = t;
			}
		}

		o = 0;
		dist = 8;
		dp = 0;
		bp = 0;
		lp = 0;
		block_end = outp + uncompressed_size;
		if (block_end > out_end)
			block_end = out_end;
		for (n = 0; n < ntoken; n++) {
			t = scratch[n];
			bmp = (t < tkn_split) ? bitmaps[bp++] : token_map_bmp[t];
			tkn = token_map_tkn[t];
			if (tkn == 1) {
				dist = distances[dp++];
			} else if (tkn == 2) {
				dist = distances[dp] | ((uint32_t)distances[dp + 1] << 8);
				dp += 2;
			}
			for (m = 0; m < 8 && outp < block_end; m++) {
				if (bmp & 1)
					*outp = literals[lp++];
				else
					*outp = *(outp - dist);
				bmp >>= 1;
				outp++;
			}
		}
		inp += compressed_size;
	}
	return (size_t)(outp - dst);
}

/* One piece of a type-14 resource fork: the offsets table says where it is. */
size_t decmpfs_type14_piece(uint8_t *dst, size_t dst_size, const uint8_t *rsrc, size_t rsrc_size,
                            size_t piece)
{
	const uint32_t *off_list = (const uint32_t *)rsrc;
	size_t off, next, expected;
	const uint8_t *src;
	size_t src_len;

	if (rsrc_size < (piece + 2) * sizeof(uint32_t))
		return 0;
	off = off_list[piece];
	next = off_list[piece + 1];
	if (next > rsrc_size || off >= next)
		return 0;
	expected = dst_size;
	src = rsrc + off;
	src_len = next - off;
	if (src_len > 0x10001)
		return 0;
	if (src_len > 0 && src[0] == 0xFF) {          /* stored as it is */
		if (src_len - 1 > expected)
			return 0;
		memcpy(dst, src + 1, src_len - 1);
		return src_len - 1;
	}
	return lzbitmap_decode(dst, expected, src, src_len);
}

/* The whole file: pieces are 64 KB, the last one is short. */
size_t decmpfs_type14(uint8_t *dst, size_t dst_size, const uint8_t *rsrc, size_t rsrc_size)
{
	size_t npieces = (dst_size + 0xFFFF) >> 16;
	size_t k, done = 0;

	for (k = 0; k < npieces; k++) {
		size_t expected = dst_size - (k << 16);
		size_t n;
		if (expected > 0x10000)
			expected = 0x10000;
		n = decmpfs_type14_piece(dst + (k << 16), expected, rsrc, rsrc_size, k);
		if (n != expected)
			return done + n;
		done += n;
	}
	return done;
}
