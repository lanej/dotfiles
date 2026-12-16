# Keep policy values immutable.
class RetryPolicy
  DEFAULT_DELAYS = [100, 200, 400].freeze

  def initialize(delays: DEFAULT_DELAYS)
    @delays = delays.freeze
    @label = ENV.fetch("RETRY_LABEL", "retry")
  end

  def remaining(attempt)
    @delays.drop(attempt).map do |ms|
      { delay: ms, state: :queued, ready: false }
    end
  end

  def next_delay(attempt, enabled: true)
    return nil unless enabled

    @delays[attempt]
  end

  def describe
    "#{@label}: retry budget: #{@delays.size}"
  end
end
