import { NextRequest, NextResponse } from 'next/server';

const BACKEND_URL = process.env.BACKEND_API_URL || 'http://127.0.0.1:8000/api';
const API_KEY = process.env.API_KEY || '';

export async function GET(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const resolvedParams = await params;
  return proxyRequest(req, resolvedParams.path);
}

export async function POST(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const resolvedParams = await params;
  return proxyRequest(req, resolvedParams.path);
}

export async function PUT(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const resolvedParams = await params;
  return proxyRequest(req, resolvedParams.path);
}

export async function DELETE(req: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const resolvedParams = await params;
  return proxyRequest(req, resolvedParams.path);
}

async function proxyRequest(req: NextRequest, pathArray: string[]) {
  const path = (pathArray || []).join('/');
  const searchParams = req.nextUrl.search;
  const url = `${BACKEND_URL}/${path}${searchParams}`;

  const headers = new Headers(req.headers);
  
  // Clean hop-by-hop and forbidden headers
  const headersToDelete = [
    'host',
    'connection',
    'keep-alive',
    'transfer-encoding',
    'content-length'
  ];
  headersToDelete.forEach(h => headers.delete(h));
  
  const token = req.cookies.get('token')?.value;
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  let body = null;
  if (req.method !== 'GET' && req.method !== 'HEAD') {
    try {
      body = await req.text();
    } catch (e) {
      body = null;
    }
  }

  const fetchOptions: RequestInit = {
    method: req.method,
    headers,
  };
  
  if (req.method !== 'GET' && req.method !== 'HEAD' && body !== null) {
    fetchOptions.body = body;
  }

  try {
    const response = await fetch(url, fetchOptions);

    const data = await response.text();
    
    let parsedData = data;
    try {
      parsedData = JSON.parse(data);
    } catch (e) {
      // Not JSON
    }

    const responseHeaders: Record<string, string> = {
      'Content-Type': 'application/json',
    };
    
    const setCookie = response.headers.get('set-cookie');
    if (setCookie) {
      responseHeaders['Set-Cookie'] = setCookie;
    }

    const nextResponse = NextResponse.json(parsedData, {
      status: response.status,
      headers: responseHeaders,
    });

    if (path === 'auth/logout') {
      nextResponse.cookies.delete('token');
      nextResponse.cookies.set('token', '', {
        path: '/',
        maxAge: 0,
        expires: new Date(0),
        httpOnly: true,
        sameSite: 'lax',
        secure: process.env.NODE_ENV === 'production',
      });
    }

    return nextResponse;
  } catch (error) {
    console.error('Proxy error:', error);
    if (path === 'auth/logout') {
      const fallbackResponse = NextResponse.json({ status: 'success', message: 'Logged out successfully' });
      fallbackResponse.cookies.delete('token');
      fallbackResponse.cookies.set('token', '', {
        path: '/',
        maxAge: 0,
        expires: new Date(0),
        httpOnly: true,
        sameSite: 'lax',
        secure: process.env.NODE_ENV === 'production',
      });
      return fallbackResponse;
    }
    return NextResponse.json({ detail: 'Internal Server Error (Proxy)' }, { status: 500 });
  }
}
