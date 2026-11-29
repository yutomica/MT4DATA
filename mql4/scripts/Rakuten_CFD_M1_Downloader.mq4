#property strict
#property script_show_inputs

enum CFD_GROUP
{
   EQUITY_CFD=0,
   COMMODITY_CFD=1
};

input CFD_GROUP TargetGroup          = EQUITY_CFD;
input int       StableSeconds        = 20;
input int       MaxLoadMinutes       = 15;
input int       ExportChunkBars      = 50000;
input string    OutputFolder         = "Rakuten_CFD_M1_Full";

string EQUITY_SYMBOLS[] = {
   "JP225.mt4","JPTPX.mt4","US30.mt4","US500.mt4","US400.mt4","NQ100.mt4",
   "USRSL.mt4","USTEC.mt4","UK100.mt4","DE40.mt4","EU50.mt4","CN50.mt4",
   "CNHS.mt4","HKHS.mt4","AU200.mt4","FR40.mt4","IT40.mt4","ES35.mt4",
   "CH20.mt4","NL25.mt4","SGMSC.mt4","TW50.mt4"
};

string COMMODITY_SYMBOLS[] = {
   "GOLD.mt4","SILVR.mt4","COPPR.mt4","PLTNM.mt4","PALDM.mt4","WTI.mt4",
   "BRENT.mt4","NLG.mt4","SOY.mt4","CORN.mt4","COFFE.mt4","SUGAR.mt4",
   "WHEAT.mt4","COCOA.mt4","COTTN.mt4","HTOIL.mt4","GASLN.mt4","LVCTL.mt4"
};

int OpenCsv(string name)
{
   return FileOpen(OutputFolder+"\\"+name,FILE_WRITE|FILE_CSV|FILE_ANSI,',');
}

string GroupName()
{
   return TargetGroup==EQUITY_CFD ? "Equity" : "Commodity";
}

bool WaitForInitialHistory(string symbol)
{
   MqlRates probe[];
   for(int i=0;i<60 && !IsStopped();i++)
   {
      ResetLastError();
      if(CopyRates(symbol,PERIOD_M1,0,10,probe)>0) return true;
      Sleep(1000);
   }
   return false;
}

bool LoadAllHistory(string symbol,long chartId,int &bars,datetime &firstDate,string &loadState)
{
   uint started=GetTickCount();
   int stableChecks=0, requiredChecks=StableSeconds*2;
   int previousBars=-1;
   datetime previousFirst=0;

   ChartSetInteger(chartId,CHART_AUTOSCROLL,false);
   ChartSetInteger(chartId,CHART_SHIFT,false);

   while(!IsStopped())
   {
      ChartNavigate(chartId,CHART_BEGIN,-100000);
      ChartRedraw(chartId);
      Sleep(500);

      bars=iBars(symbol,PERIOD_M1);
      firstDate=(datetime)SeriesInfoInteger(symbol,PERIOD_M1,SERIES_FIRSTDATE);
      if(firstDate<=0 && bars>0) firstDate=iTime(symbol,PERIOD_M1,bars-1);

      if(bars>previousBars || (firstDate>0 && (previousFirst==0 || firstDate<previousFirst)))
         stableChecks=0;
      else
         stableChecks++;

      previousBars=bars;
      previousFirst=firstDate;
      Comment("Rakuten CFD M1 history loading\n",symbol,
              "\nBars: ",bars,
              "\nFirst: ",TimeToString(firstDate,TIME_DATE|TIME_MINUTES),
              "\nStable: ",stableChecks/2," / ",StableSeconds," sec");

      if(stableChecks>=requiredChecks)
      {
         loadState="STABLE";
         return bars>0;
      }
      if((GetTickCount()-started)>(uint)(MaxLoadMinutes*60000))
      {
         loadState="TIMEOUT";
         return bars>0;
      }
   }
   loadState="STOPPED";
   return false;
}

int CopyLoadedRates(string symbol,int startPos,int count,MqlRates &rates[])
{
   for(int i=0;i<30 && !IsStopped();i++)
   {
      ResetLastError();
      int copied=CopyRates(symbol,PERIOD_M1,startPos,count,rates);
      if(copied>0) return copied;
      Sleep(1000);
   }
   return -1;
}

void ExportSymbol(string symbol,int summary)
{
   ResetLastError();
   if(!SymbolSelect(symbol,true))
   {
      FileWrite(summary,symbol,"NOT_AVAILABLE",0,"","",GetLastError());
      return;
   }
   if(!WaitForInitialHistory(symbol))
   {
      FileWrite(summary,symbol,"NO_INITIAL_HISTORY",0,"","",GetLastError());
      return;
   }

   long chartId=ChartOpen(symbol,PERIOD_M1);
   if(chartId==0)
   {
      FileWrite(summary,symbol,"CHART_OPEN_ERROR",0,"","",GetLastError());
      return;
   }

   int bars=0;
   datetime firstDate=0;
   string loadState="";
   bool loaded=LoadAllHistory(symbol,chartId,bars,firstDate,loadState);
   if(!loaded)
   {
      FileWrite(summary,symbol,loadState,0,"","",GetLastError());
      ChartClose(chartId);
      return;
   }

   int file=OpenCsv(symbol+"_M1.csv");
   if(file==INVALID_HANDLE)
   {
      FileWrite(summary,symbol,"FILE_ERROR",0,TimeToString(firstDate),"",GetLastError());
      ChartClose(chartId);
      return;
   }
   FileWrite(file,"Date","Time","Open","High","Low","Close","TickVolume");

   int digits=(int)MarketInfo(symbol,MODE_DIGITS);
   int oldestShift=bars-1;
   long total=0;
   datetime firstWritten=0,lastWritten=0;
   MqlRates rates[];

   while(oldestShift>=0 && !IsStopped())
   {
      int count=MathMin(ExportChunkBars,oldestShift+1);
      int startPos=oldestShift-count+1;
      int copied=CopyLoadedRates(symbol,startPos,count,rates);
      if(copied<0)
      {
         loadState="EXPORT_ERROR";
         break;
      }

      for(int i=0;i<copied;i++)
      {
         if(lastWritten>0 && rates[i].time<=lastWritten) continue;
         FileWrite(file,TimeToString(rates[i].time,TIME_DATE),
                   TimeToString(rates[i].time,TIME_MINUTES),
                   DoubleToString(rates[i].open,digits),DoubleToString(rates[i].high,digits),
                   DoubleToString(rates[i].low,digits),DoubleToString(rates[i].close,digits),
                   rates[i].tick_volume);
         if(firstWritten==0) firstWritten=rates[i].time;
         lastWritten=rates[i].time;
         total++;
      }
      FileFlush(file);
      oldestShift=startPos-1;
      Comment("Rakuten CFD M1 export\n",symbol,
              "\nExported: ",total," / ",bars);
   }

   FileClose(file);
   ChartClose(chartId);
   string status=(total>0 && loadState!="EXPORT_ERROR") ? loadState : "EXPORT_ERROR";
   FileWrite(summary,symbol,status,total,
             TimeToString(firstWritten,TIME_DATE|TIME_MINUTES),
             TimeToString(lastWritten,TIME_DATE|TIME_MINUTES),GetLastError());
   FileFlush(summary);
   Print(symbol,": ",status," bars=",total,
         " first=",TimeToString(firstWritten)," last=",TimeToString(lastWritten));
}

void OnStart()
{
   if(!TerminalInfoInteger(TERMINAL_CONNECTED) || AccountNumber()==0)
   {
      Alert("Connect to the appropriate Rakuten MT4 CFD account before running.");
      return;
   }

   long maxBars=TerminalInfoInteger(TERMINAL_MAXBARS);
   if(maxBars<1000000)
   {
      Alert("Max bars in chart is only ",maxBars,
            ". Set Tools > Options > Charts > Max bars in chart to 999999999, restart MT4, and run again.");
      return;
   }

   string summaryName="_download_summary_"+GroupName()+"_"+IntegerToString(AccountNumber())+".csv";
   int summary=OpenCsv(summaryName);
   if(summary==INVALID_HANDLE)
   {
      Alert("Summary file could not be opened. Error: ",GetLastError());
      return;
   }
   FileWrite(summary,"Symbol","Status","Bars","FirstWritten","LastWritten","Error");
   FileFlush(summary);

   int total=TargetGroup==EQUITY_CFD ? ArraySize(EQUITY_SYMBOLS) : ArraySize(COMMODITY_SYMBOLS);
   for(int i=0;i<total && !IsStopped();i++)
   {
      string symbol=TargetGroup==EQUITY_CFD ? EQUITY_SYMBOLS[i] : COMMODITY_SYMBOLS[i];
      ExportSymbol(symbol,summary);
   }

   FileClose(summary);
   Comment("");
   if(!IsStopped())
      Alert("Rakuten CFD M1 export finished: ",GroupName(),
            ". Check MQL4\\Files\\",OutputFolder,".");
}
