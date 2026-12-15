//! DEFLATE (RFC 1951) fixed-Huffman + greedy LZ77, zlib wrapper (RFC 1950).
//! Exists so screenshots are kilobytes, not stored-block hundreds of KB,
//! without adding a compression crate to the thin core.

const LENGTH_BASE: [u16; 29] = [
    3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115,
    131, 163, 195, 227, 258,
];
const LENGTH_EXTRA: [u32; 29] = [
    0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0,
];
const DIST_BASE: [u16; 30] = [
    1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537,
    2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577,
];
const DIST_EXTRA: [u32; 30] = [
    0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13,
    13,
];

struct BitWriter {
    out: Vec<u8>,
    acc: u32,
    nbits: u32,
}

impl BitWriter {
    fn new() -> Self {
        Self { out: Vec::new(), acc: 0, nbits: 0 }
    }
    /// Write `n` bits, LSB first (extra-bits fields, block header).
    fn bits(&mut self, value: u32, n: u32) {
        self.acc |= value << self.nbits;
        self.nbits += n;
        while self.nbits >= 8 {
            self.out.push((self.acc & 0xff) as u8);
            self.acc >>= 8;
            self.nbits -= 8;
        }
    }
    /// Write a Huffman code (stored MSB-first, so reverse it).
    fn code(&mut self, code: u32, n: u32) {
        self.bits(code.reverse_bits() >> (32 - n), n);
    }
    fn finish(mut self) -> Vec<u8> {
        if self.nbits > 0 {
            self.out.push((self.acc & 0xff) as u8);
        }
        self.out
    }
}

/// Fixed literal/length code for symbol 0..=287 (RFC 1951 §3.2.6).
fn lit_code(sym: u16) -> (u32, u32) {
    match sym {
        0..=143 => (0x30 + sym as u32, 8),
        144..=255 => (0x190 + (sym as u32 - 144), 9),
        256..=279 => (sym as u32 - 256, 7),
        _ => (0xc0 + (sym as u32 - 280), 8),
    }
}

fn emit_match(w: &mut BitWriter, len: usize, dist: usize) {
    let li = (0..29).rev().find(|&i| LENGTH_BASE[i] as usize <= len).unwrap_or(0);
    let (code, n) = lit_code(257 + li as u16);
    w.code(code, n);
    if LENGTH_EXTRA[li] > 0 {
        w.bits((len - LENGTH_BASE[li] as usize) as u32, LENGTH_EXTRA[li]);
    }
    let di = (0..30).rev().find(|&i| DIST_BASE[i] as usize <= dist).unwrap_or(0);
    w.code(di as u32, 5); // fixed distance codes are all 5 bits
    if DIST_EXTRA[di] > 0 {
        w.bits((dist - DIST_BASE[di] as usize) as u32, DIST_EXTRA[di]);
    }
}

/// Compress into a zlib stream. Greedy hash-chain LZ77, window 32 KiB.
pub fn zlib_compress(data: &[u8]) -> Vec<u8> {
    let mut w = BitWriter::new();
    w.bits(1, 1); // BFINAL
    w.bits(0b01, 2); // BTYPE = fixed Huffman
    const HASH_BITS: u32 = 15;
    let mut head = vec![-1i64; 1 << HASH_BITS];
    let mut prev = vec![-1i64; data.len()];
    let hash = |i: usize| -> usize {
        let v = u32::from_le_bytes([data[i], data[i + 1], data[i + 2], 0]);
        ((v.wrapping_mul(0x9e37_79b1)) >> (32 - HASH_BITS)) as usize
    };
    let mut i = 0;
    while i < data.len() {
        let (mut best_len, mut best_dist) = (0usize, 0usize);
        if i + 3 <= data.len() {
            let h = hash(i);
            let mut cand = head[h];
            let mut tries = 0;
            while cand >= 0 && tries < 64 {
                let c = cand as usize;
                let dist = i - c;
                if dist > 32_768 {
                    break;
                }
                let max = (data.len() - i).min(258);
                let mut len = 0;
                while len < max && data[c + len] == data[i + len] {
                    len += 1;
                }
                if len >= 3 && len > best_len {
                    best_len = len;
                    best_dist = dist;
                    if len >= 258 {
                        break;
                    }
                }
                cand = prev[c];
                tries += 1;
            }
            prev[i] = head[h];
            head[h] = i as i64;
        }
        if best_len >= 3 {
            emit_match(&mut w, best_len, best_dist);
            // Index skipped positions too, so later matches stay findable.
            for j in i + 1..(i + best_len).min(data.len().saturating_sub(2)) {
                let h = hash(j);
                prev[j] = head[h];
                head[h] = j as i64;
            }
            i += best_len;
        } else {
            let (code, n) = lit_code(data[i] as u16);
            w.code(code, n);
            i += 1;
        }
    }
    let (code, n) = lit_code(256);
    w.code(code, n);
    let mut out = vec![0x78, 0x9c];
    out.extend_from_slice(&w.finish());
    let (mut a, mut b) = (1u32, 0u32);
    for &x in data {
        a = (a + x as u32) % 65_521;
        b = (b + a) % 65_521;
    }
    out.extend_from_slice(&((b << 16) | a).to_be_bytes());
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn compresses_repetitive_and_empty() {
        let data = vec![244u8, 246, 250].repeat(50_000);
        let z = zlib_compress(&data);
        assert!(z.len() < data.len() / 20, "zlib {} vs raw {}", z.len(), data.len());
        assert_eq!(&z[..2], &[0x78, 0x9c]);
        let empty = zlib_compress(&[]);
        assert!(empty.len() < 16);
        let varied: Vec<u8> = (0..10_000u32).map(|i| (i * 37 % 251) as u8).collect();
        assert!(zlib_compress(&varied).len() < varied.len());
    }
}
