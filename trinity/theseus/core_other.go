//go:build !unix

package main

// Windows Error Reporting settings are the responsibility of the operator.
func disableCoreDumps() error { return nil }
