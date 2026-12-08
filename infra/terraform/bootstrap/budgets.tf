# Spend alerts for the whole AWS account: one monthly budget with three alert
# levels, plus Cost Anomaly Detection for sudden jumps in a single service.
# Design: project_plan_v7.md section 6 (guardrails), ADR-006.

# --- Config -------------------------------------------------------------------

variable "alert_email" {
  description = "Address that receives budget and anomaly alerts. Set it in terraform.tfvars (gitignored)."
  type        = string
  # DECISION: sensitive, because the repo is public and terraform.yml prints plans in PR logs.
  sensitive = true
}

variable "monthly_budget_usd" {
  description = "Monthly ceiling from the project plan. Alerts use absolute dollars, not a percentage of this."
  type        = number
  default     = 100
}

variable "budget_alerts" {
  description = "Alert levels in USD. AWS allows at most 5 per budget."
  type = map(object({
    type = string # ACTUAL = already spent, FORECASTED = predicted month-end total
    usd  = number
  }))
  default = {
    early_warning = { type = "FORECASTED", usd = 50 }
    investigate   = { type = "ACTUAL", usd = 70 }
    stop_and_fix  = { type = "ACTUAL", usd = 90 }
  }
}

variable "anomaly_min_impact_usd" {
  description = "Ignore anomalies smaller than this. A GPU node forgotten for a day costs about 8 USD."
  type        = number
  default     = 5
}

# --- Monthly budget -----------------------------------------------------------

resource "aws_budgets_budget" "monthly" {
  name         = "traffic-mlops-monthly"
  budget_type  = "COST"
  time_unit    = "MONTHLY"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"

  # DECISION: no tag filter. The budget covers the whole account, so a resource
  # that was never tagged still counts.

  cost_types {
    # DECISION: ignore credits and refunds. With them included, AWS credits can hold
    # the total near $0, and no alert fires until the credits run out.
    include_credit = false
    include_refund = false
  }

  dynamic "notification" {
    for_each = var.budget_alerts
    content {
      notification_type          = notification.value.type
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value.usd
      threshold_type             = "ABSOLUTE_VALUE"
      subscriber_email_addresses = [var.alert_email]
    }
  }
}

# --- Cost Anomaly Detection ---------------------------------------------------

# AWS allows one SERVICE monitor per account and often creates it for you.
# If yours already exists, import it before the first apply.
resource "aws_ce_anomaly_monitor" "services" {
  name              = "traffic-mlops-services"
  monitor_type      = "DIMENSIONAL"
  monitor_dimension = "SERVICE"
}

resource "aws_ce_anomaly_subscription" "daily_email" {
  name             = "traffic-mlops-daily"
  monitor_arn_list = [aws_ce_anomaly_monitor.services.arn]

  # DECISION: DAILY, because IMMEDIATE needs an SNS topic, and janitor.yml is
  # the fast (hourly) guardrail for a forgotten GPU node.
  frequency = "DAILY"

  subscriber {
    type    = "EMAIL"
    address = var.alert_email
  }

  threshold_expression {
    dimension {
      key           = "ANOMALY_TOTAL_IMPACT_ABSOLUTE"
      match_options = ["GREATER_THAN_OR_EQUAL"]
      values        = [tostring(var.anomaly_min_impact_usd)]
    }
  }
}
