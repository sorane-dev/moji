//! Compact little-endian binary codec for contextual Mincho finish models.
//! Keeps bit-exact `f32`/`f64` weights while eliminating JSON size and parse overhead.

#[allow(dead_code)]
pub const MAGIC_PEN: [u8; 4] = *b"MKFP";
#[cfg_attr(not(feature = "ink-models"), allow(dead_code))]
pub const MAGIC_FEET: [u8; 4] = *b"MKFF";
#[cfg_attr(not(feature = "ink-models"), allow(dead_code))]
pub const MAGIC_CROSSBAR: [u8; 4] = *b"MKFC";
#[allow(dead_code)]
pub const CODEC_VERSION: u8 = 1;

#[allow(dead_code)]
pub struct Writer {
    buf: Vec<u8>,
}

#[allow(dead_code)]
impl Writer {
    pub fn with_header(magic: [u8; 4], capacity: usize) -> Self {
        let mut buf = Vec::with_capacity(capacity);
        buf.extend_from_slice(&magic);
        buf.push(CODEC_VERSION);
        Self { buf }
    }

    pub fn write_u8(&mut self, v: u8) {
        self.buf.push(v);
    }

    pub fn write_u32(&mut self, v: u32) {
        self.buf.extend_from_slice(&v.to_le_bytes());
    }

    pub fn write_f32_slice(&mut self, values: &[f32]) {
        self.buf.reserve(values.len() * 4);
        for &v in values {
            self.buf.extend_from_slice(&v.to_le_bytes());
        }
    }

    pub fn write_f64_slice(&mut self, values: &[f64]) {
        self.buf.reserve(values.len() * 8);
        for &v in values {
            self.buf.extend_from_slice(&v.to_le_bytes());
        }
    }

    pub fn finish(self) -> Vec<u8> {
        self.buf
    }
}

#[allow(dead_code)]
pub struct Reader<'a> {
    data: &'a [u8],
    pos: usize,
}

#[allow(dead_code)]
impl<'a> Reader<'a> {
    pub fn new(data: &'a [u8], expected_magic: [u8; 4]) -> Result<Self, String> {
        if data.len() < 5 {
            return Err("truncated binary finish model".into());
        }
        if data[..4] != expected_magic {
            return Err("unexpected binary finish magic".into());
        }
        if data[4] != CODEC_VERSION {
            return Err(format!("unsupported binary finish codec version {}", data[4]));
        }
        Ok(Self { data, pos: 5 })
    }

    fn take(&mut self, n: usize) -> Result<&'a [u8], String> {
        let end = self
            .pos
            .checked_add(n)
            .ok_or_else(|| "binary finish offset overflow".to_string())?;
        if end > self.data.len() {
            return Err("unexpected EOF in binary finish model".into());
        }
        let slice = &self.data[self.pos..end];
        self.pos = end;
        Ok(slice)
    }

    pub fn read_u8(&mut self) -> Result<u8, String> {
        Ok(self.take(1)?[0])
    }

    pub fn read_u32(&mut self) -> Result<u32, String> {
        let bytes: [u8; 4] = self.take(4)?.try_into().unwrap();
        Ok(u32::from_le_bytes(bytes))
    }

    pub fn read_f32_vec(&mut self, count: usize) -> Result<Vec<f32>, String> {
        let bytes = self.take(
            count
                .checked_mul(4)
                .ok_or_else(|| "f32 count overflow".to_string())?,
        )?;
        Ok(bytes
            .as_chunks::<4>()
            .0
            .iter()
            .copied()
            .map(f32::from_le_bytes)
            .collect())
    }

    pub fn read_f64_vec(&mut self, count: usize) -> Result<Vec<f64>, String> {
        let bytes = self.take(
            count
                .checked_mul(8)
                .ok_or_else(|| "f64 count overflow".to_string())?,
        )?;
        Ok(bytes
            .as_chunks::<8>()
            .0
            .iter()
            .copied()
            .map(f64::from_le_bytes)
            .collect())
    }

    pub fn read_f64_array<const N: usize>(&mut self) -> Result<[f64; N], String> {
        let v = self.read_f64_vec(N)?;
        v.try_into()
            .map_err(|_| "binary finish fixed array length mismatch".to_string())
    }

    pub fn finish(&self) -> Result<(), String> {
        if self.pos != self.data.len() {
            return Err("trailing bytes in binary finish model".into());
        }
        Ok(())
    }
}
