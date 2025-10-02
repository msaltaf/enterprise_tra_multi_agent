#!/usr/bin/env node
import 'source-map-support/register';
import * as cdk from 'aws-cdk-lib';
import { TRASimpleStack } from '../lib/trasimple-stack';

const app = new cdk.App();
new TRASimpleStack(app, 'TRASimpleStack', {
  /* If you want to specify env explicitly, uncomment and set account/region
  env: { account: process.env.CDK_DEFAULT_ACCOUNT, region: process.env.CDK_DEFAULT_REGION }
  */
});
