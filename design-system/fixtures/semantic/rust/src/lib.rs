#[derive(Debug)]
pub enum PackError {
    NoSolution { rejection_counts: usize },
    InvalidRequest(String),
}

pub struct Counter {
    pub count: usize,
}

impl Counter {
    pub fn calculate(&self, value: usize) -> usize {
        self.count + value
    }
}

pub fn attempt(counter: &Counter) -> Result<usize, PackError> {
    let total = counter.calculate(2);
    if total == 0 {
        Err(PackError::NoSolution { rejection_counts: 1 })
    } else {
        Ok(total)
    }
}
