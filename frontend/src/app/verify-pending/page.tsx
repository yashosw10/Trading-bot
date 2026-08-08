'use client';

import { useState, Suspense } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { MailCheck, AlertCircle, ArrowRight, RefreshCw, KeyRound } from 'lucide-react';

function VerifyOTPContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const email = searchParams.get('email');

  const [otp, setOtp] = useState('');
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [loading, setLoading] = useState(false);
  const [resendLoading, setResendLoading] = useState(false);

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email) {
      setError('Missing email address. Please return to login.');
      return;
    }
    
    if (otp.length !== 6) {
      setError('OTP must be 6 digits.');
      return;
    }

    setLoading(true);
    setError('');

    try {
      const res = await fetch('/api/proxy/auth/verify', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, otp }),
      });

      const data = await res.json();

      if (!res.ok) {
        throw new Error(data.detail || 'Verification failed');
      }

      setSuccess('Email verified successfully! Redirecting to login...');
      setTimeout(() => {
        router.push('/login');
      }, 2000);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleResend = async () => {
    if (!email) return;
    setResendLoading(true);
    setError('');
    setSuccess('');
    
    try {
      const res = await fetch('/api/proxy/auth/resend-otp', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email }),
      });

      const data = await res.json();

      if (!res.ok) {
        throw new Error(data.detail || 'Failed to resend OTP');
      }

      setSuccess('A new OTP has been sent to your email.');
    } catch (err: any) {
      setError(err.message);
    } finally {
      setResendLoading(false);
    }
  };

  if (!email) {
    return (
      <div className="sm:mx-auto sm:w-full sm:max-w-md relative z-10 text-center">
        <h2 className="text-3xl font-extrabold text-white tracking-tight">Missing Information</h2>
        <p className="mt-4 text-sm text-gray-400">No email was provided to verify.</p>
        <div className="mt-8">
          <Link
            href="/login"
            className="inline-flex justify-center py-2.5 px-6 border border-gray-700 rounded-lg text-sm font-medium text-gray-300 bg-black/40 hover:bg-gray-800 transition-colors"
          >
            Return to Login
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="sm:mx-auto sm:w-full sm:max-w-md relative z-10">
      <div className="text-center">
        <div className="mx-auto flex items-center justify-center h-16 w-16 rounded-full bg-emerald-500/20 mb-6">
          <MailCheck className="h-8 w-8 text-emerald-400" />
        </div>
        <h2 className="text-3xl font-extrabold text-white tracking-tight">
          Check your email
        </h2>
        <p className="mt-4 text-sm text-gray-400 max-w-sm mx-auto">
          We've sent a 6-digit verification code to <span className="font-semibold text-gray-200">{email}</span>.
        </p>
      </div>

      <div className="mt-8 bg-gray-900/50 backdrop-blur-xl border border-gray-800/60 py-8 px-4 shadow-[0_8px_32px_0_rgba(0,0,0,0.36)] sm:rounded-2xl sm:px-10 transition-all duration-300">
        <form className="space-y-6" onSubmit={handleVerify}>
          {error && (
            <div className="bg-red-500/10 border border-red-500/50 rounded-lg p-3 flex items-center gap-3 text-red-400 text-sm">
              <AlertCircle className="h-5 w-5 flex-shrink-0" />
              <p>{error}</p>
            </div>
          )}
          
          {success && (
            <div className="bg-emerald-500/10 border border-emerald-500/50 rounded-lg p-3 flex items-center gap-3 text-emerald-400 text-sm">
              <MailCheck className="h-5 w-5 flex-shrink-0" />
              <p>{success}</p>
            </div>
          )}

          <div>
            <label className="block text-sm font-medium text-gray-300">
              6-Digit Code
            </label>
            <div className="mt-2 relative rounded-md shadow-sm">
              <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
                <KeyRound className="h-5 w-5 text-gray-500" />
              </div>
              <input
                type="text"
                required
                maxLength={6}
                value={otp}
                onChange={(e) => setOtp(e.target.value.replace(/[^0-9]/g, ''))}
                className="block w-full pl-10 bg-black/40 border border-gray-700 rounded-lg py-2.5 text-white focus:ring-2 focus:ring-emerald-500 focus:border-transparent transition-colors sm:text-lg tracking-[0.5em] text-center"
                placeholder="000000"
              />
            </div>
          </div>

          <div>
            <button
              type="submit"
              disabled={loading || success.includes('Redirecting')}
              className="w-full flex justify-center items-center gap-2 py-2.5 px-4 border border-transparent rounded-lg shadow-sm text-sm font-medium text-white bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-500 hover:to-teal-500 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-emerald-500 disabled:opacity-50 disabled:cursor-not-allowed transition-all"
            >
              {loading ? 'Verifying...' : 'Verify Code'}
              {!loading && <ArrowRight className="h-4 w-4" />}
            </button>
          </div>
        </form>

        <div className="mt-6 border-t border-gray-800 pt-6 text-center">
          <p className="text-sm text-gray-400 mb-4">Didn't receive the code or need a new one?</p>
          <button
            onClick={handleResend}
            disabled={resendLoading}
            className="inline-flex justify-center items-center gap-2 py-2 px-4 border border-gray-700 rounded-lg text-sm font-medium text-gray-300 bg-black/40 hover:bg-gray-800 transition-colors disabled:opacity-50"
          >
            <RefreshCw className={`h-4 w-4 ${resendLoading ? 'animate-spin' : ''}`} />
            {resendLoading ? 'Sending...' : 'Resend Code'}
          </button>
        </div>
      </div>
    </div>
  );
}

export default function VerifyPendingPage() {
  return (
    <div className="min-h-screen bg-black flex flex-col justify-center py-12 sm:px-6 lg:px-8 relative overflow-hidden">
      <div className="absolute top-[-10%] right-[-10%] w-[40%] h-[40%] bg-emerald-600/20 rounded-full blur-[120px] pointer-events-none" />
      <div className="absolute bottom-[-10%] left-[-10%] w-[40%] h-[40%] bg-blue-600/20 rounded-full blur-[120px] pointer-events-none" />

      <Suspense fallback={<div className="text-center text-white relative z-10">Loading...</div>}>
        <VerifyOTPContent />
      </Suspense>
    </div>
  );
}
