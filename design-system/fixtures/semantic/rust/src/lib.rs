#[derive(Debug)]
pub enum PackError {
    NoSolution { rejection_counts: usize },
    InvalidRequest(String),
}
pub struct Counter { pub count: usize }
impl Counter {
    pub fn calculate(&self, value: usize) -> usize {
        self.count + value
    }
}
#[inline]
fn double(value: usize) -> usize { value * 2 }

pub fn attempt(counter: &Counter) -> Result<usize, PackError> {
    let total = double(counter.calculate(2));
    if total == 0 { return Err(PackError::NoSolution { rejection_counts: 1 }); }
    let _message = format!("value={total}");
    if total > 1000 { panic!("unexpected total"); }
    let result = if total > 1 { Ok(total) } else { Err(PackError::InvalidRequest(_message)) };
    if total > 1 { Ok(double(total)) } else {
        match result {
            Ok(value) => Ok(value),
            Err(error) => Err(error),
        }
    }
}
