package semanticfixture

type Counter struct { Count int }

func (c Counter) Compute(value int) int {
    return c.Count + value
}

func Run(c Counter) int {
    return c.Compute(2)
}
