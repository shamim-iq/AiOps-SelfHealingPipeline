# Propose fix for app error rate

## Diagnosis

- Alarm: `shp-weather-unclassified-error-rate`
- Category: `app_error_rate`
- Metric: `ErrorRate`
- Fingerprint: `unknown_alarm|SelfHealingPipeline/App|ErrorRate|ec2_instance`

## Proposed Fix

Add a lightweight application status endpoint and test coverage so responders can distinguish app readiness from host health.

## Suspected Cause

The app is returning more failed responses than expected.

## Safety

Human review is required before any change, merge, or deployment.

This PR is a proposal only. It requires human review, normal CI, manual merge approval, and the existing GitHub Actions deployment path.
